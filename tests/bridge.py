"""Run with python3 tests/bridge.py path/to/media-nvim path/to/fixtures."""
import base64
import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time
import unittest

helper, fixtures = sys.argv[1], Path(sys.argv[2]).resolve()
MAX_NATIVE = 2097152


def control(op, **fields):
    return json.dumps(dict(v=1, op=op, **fields)).encode() + b'\n'


class Bridge(unittest.TestCase):
    def setUp(self):
        self.child = subprocess.Popen([helper], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            env=dict(os.environ, MEDIA_NVIM_NULL_AUDIO='1', MEDIA_NVIM_STATS='1'))
        self.pending = bytearray()
        self.max_drawing = 196640

    def tearDown(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.communicate(timeout=2)

    def send(self, op, **fields):
        self.child.stdin.write(control(op, **fields))

    def record(self, timeout=3):
        deadline = time.monotonic() + timeout
        while b'\n' not in self.pending:
            if not select.select([self.child.stdout], [], [], max(0, deadline-time.monotonic()))[0]:
                raise TimeoutError(self.pending[:100])
            chunk = os.read(self.child.stdout.fileno(), 4096)
            if not chunk:
                self.fail(self.child.stderr.read())
            self.pending += chunk
            self.assertLess(len(self.pending), MAX_NATIVE+4096)
        line, self.pending = self.pending.split(b'\n', 1)
        if line.startswith(b'F '):
            header, data = line.split(b'\t')
            _, generation, seq = header.split()
            if data.startswith((b'\x1b_G', b'\x1bP')):
                self.assertLessEqual(len(line)+1, MAX_NATIVE)
                self.assertTrue(data.endswith(b'\x1b\\'))
                self.assertNotIn(b'\x1b[', data)
                self.max_drawing = MAX_NATIVE
            else:
                self.assertLessEqual(len(line)+1, 196704)
                self.assertTrue(data.endswith(b'\x1b[?7h'))
            return dict(event='frame',generation=int(generation),seq=int(seq),data=data)
        event = json.loads(line)
        self.assertEqual(event['v'],1)
        self.assertNotEqual(event['event'], 'error', event)
        return event

    def wait(self, kind, **fields):
        for _ in range(50):
            event = self.record()
            if event['event'] == kind and all(event[k] == v for k,v in fields.items()):
                return event
            self.assertNotEqual(event['event'],'frame',event['generation'])
        self.fail('event not received')

    def no_frame(self):
        with self.assertRaises(TimeoutError):
            while True:
                self.assertNotEqual(self.record(.15)['event'], 'frame')

    def start(self, file='sync.mkv', **limits):
        line = control('open',path=str(fixtures/file),cols=80,rows=24,**limits)
        self.child.stdin.write(line[:7])
        self.child.stdin.write(line[7:])
        return self.wait('ready')

    def stop(self, eof=False):
        start = time.monotonic()
        if eof:
            self.child.stdin.close()
        else:
            self.send('stop')
        self.assertEqual(self.child.wait(timeout=2),0)
        stats = json.loads(self.child.stderr.read())
        print('shutdown ms',round((time.monotonic()-start)*1000,1),stats)
        self.assertLessEqual(stats['peak_drawing_bytes'], self.max_drawing)
        return stats

    def test_backpressure(self):
        ready = self.start()
        self.assertIs(ready['graphics'], True)
        self.assertEqual((ready['fps'], ready['workers'], ready['cells']), (30,1,1920))
        self.assertEqual(ready['hwdec_requested'], 'no')
        self.assertEqual((ready['renderer'],ready['hwdec'],ready['audio']),('sw','no','null'))
        self.wait('frame',generation=1,seq=1)
        time.sleep(.4)
        self.send('pause')
        self.wait('state',paused=True)
        self.send('resize',cols=21,rows=11,generation=2)
        self.wait('state',generation=2,paused=True)
        self.send('credit',generation=2,seq=1)
        self.no_frame()
        self.child.stdin.write(control('credit',generation=1,seq=1)*2)
        resized = self.wait('frame',generation=2,seq=2)
        self.assertEqual(resized['data'].count('▀'.encode()),231)
        self.send('credit',generation=1,seq=1)
        self.child.stdin.write(b''.join(control('seek',generation=i,seconds=delta)
            for i,delta in enumerate([2,2,-1,2],start=3)))
        self.wait('state',generation=6,seeking=False)
        self.send('resize',cols=5,rows=5,generation=4)
        self.no_frame()
        self.send('credit',generation=2,seq=2)
        current = self.wait('frame',generation=6,seq=3)
        self.assertNotEqual(current['data'],resized['data'])
        self.send('pause')
        self.wait('state',paused=False)
        self.send('credit',generation=2,seq=2)
        self.no_frame()
        stats = self.stop()
        self.assertEqual(stats['frames'],3)
        self.assertGreater(stats['replaced'],3)

    def test_live_graphics_switch(self):
        self.start()
        self.wait('frame', generation=1, seq=1)
        self.send('pause')
        self.wait('state', paused=True)
        self.send('seek', generation=2, seconds=3)
        paused = self.wait('state', generation=2, paused=True, seeking=False)
        self.assertGreaterEqual(paused['position'], 2.95)

        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=2, seq=2)

        # Use the same 80x48 surface for all three presenters. A switch must
        # repaint but still wait for the previous drawing's exact credit.
        def switch(generation, **options):
            self.send('resize', cols=80, rows=24, generation=generation, **options)
            state = self.wait('state', generation=generation, paused=True)
            self.assertEqual(state['position'], paused['position'])
            self.send('credit', generation=generation, seq=generation-1)
            self.no_frame()
            self.send('credit', generation=generation-1, seq=generation-1)
            return self.wait('frame', generation=generation, seq=generation)['data']

        kitty = dict(kind='kitty', width=80, height=48, id=47)
        frame = switch(3, graphics=kitty)
        self.assertTrue(frame.startswith(b'\x1b_G'))
        self.assertIn(b'i=47,p=1,s=80,v=48,c=80,r=24,', frame)
        frame = switch(4, graphics=dict(kitty, kind='sixel'))
        self.assertTrue(frame.startswith(b'\x1bP'))
        self.assertEqual(switch(5).count('▀'.encode()), 1920)
        self.send('pause')
        self.wait('state', paused=False)
        self.send('resize', cols=40, rows=12, generation=6, graphics=kitty)
        self.send('credit', generation=5, seq=5)
        self.assertIn(b'c=40,r=12,', self.wait('frame', generation=6, seq=6)['data'])
        self.stop()

    def test_large_graphics(self):
        large = dict(kind='kitty', width=2**32-1, height=2**32-1, id=31)
        self.start('still.png', graphics=large)
        frame = self.wait('frame', generation=1)['data']
        self.assertGreater(len(frame), 196704)
        self.assertIn(b's=640', frame)
        self.assertIn(b'v=384', frame)
        self.send('resize', cols=80, rows=24, generation=2, graphics=dict(large, kind='sixel'))
        self.send('credit', generation=1, seq=1)
        self.assertIn(b'"1;1;640;384#', self.wait('frame', generation=2)['data'])
        self.stop()

    def test_still_zoom(self):
        graphics = dict(kind='kitty', width=80, height=48, id=37)
        ready = self.start('still.png', graphics=graphics)
        self.assertIs(ready['zoom'], True)
        self.assertTrue(ready['still'])
        original = self.wait('frame', generation=1, seq=1)

        def zoom(frame, steps, scale):
            generation = frame['generation'] + abs(steps)
            self.child.stdin.write(b''.join(control('zoom', direction=1 if steps > 0 else -1,
                generation=i) for i in range(frame['generation']+1, generation+1)))
            self.wait('state', generation=generation, zoom=scale)
            self.send('credit', generation=frame['generation'], seq=frame['seq'])
            result = self.wait('frame', generation=generation, seq=frame['seq']+1)
            self.assertIn(b's=80,v=48,', result['data'])
            return result

        # At half scale the coloured rectangle must be centered in black space.
        small = zoom(original, -5, .5)
        rgb = b''.join(base64.b64decode(chunk.split(b';', 1)[1])
                       for chunk in small['data'].split(b'\x1b\\') if chunk)
        self.assertEqual(len(rgb), 80 * 48 * 3)
        lit = [i for i in range(80*48) if max(rgb[3*i:3*i+3]) > 64]
        xs, ys = [i % 80 for i in lit], [i // 80 for i in lit]
        self.assertAlmostEqual(min(xs)+max(xs), 79, delta=2)
        self.assertAlmostEqual(min(ys)+max(ys), 47, delta=2)
        self.assertAlmostEqual(max(ys)-min(ys)+1, 24, delta=1)
        large = zoom(small, 13, 4)
        self.assertNotEqual(large['data'], original['data'])
        self.assertEqual(zoom(large, -8, 1)['data'], original['data'])
        self.stop()

    def test_paused_timeline_and_zoom(self):
        self.assertIs(self.start()['timeline'], True)
        self.wait('frame', generation=1)
        self.send('pause')
        self.wait('state', paused=True)
        self.child.stdin.write(b''.join(control('seekto', fraction=f, generation=i)
                                       for i, f in enumerate([.2, .8, .425], 2)))
        paused = self.wait('state', generation=4, seeking=False, paused=True)
        self.assertAlmostEqual(paused['position'], 4.25, delta=.05)
        self.send('credit', generation=1, seq=1)
        original = self.wait('frame', generation=4, seq=2)
        self.send('zoom', generation=5, direction=1)
        zoom = self.wait('state', generation=5, paused=True)
        self.assertAlmostEqual(zoom['zoom'], 2**.25)
        self.assertEqual(zoom['position'], paused['position'])
        self.send('zoom', generation=4, direction=1)
        self.send('credit', generation=5, seq=2)
        self.no_frame()
        self.send('credit', generation=4, seq=2)
        larger = self.wait('frame', generation=5, seq=3)
        self.assertEqual(larger['data'].count('▀'.encode()), 1920)
        self.assertNotEqual(larger['data'], original['data'])
        self.send('zoom', generation=6, direction=-1)
        self.send('credit', generation=5, seq=3)
        self.assertEqual(self.wait('frame', generation=6)['data'], original['data'])
        self.send('zoom', generation=7, direction=-1)
        self.send('resize', generation=8, cols=40, rows=12)
        self.send('seekto', generation=9, fraction=0)
        state = self.wait('state', generation=9, paused=True, seeking=False)
        self.assertAlmostEqual(state['zoom'], 2**(-.25))
        self.assertAlmostEqual(state['position'], 0, delta=.05)
        self.assertEqual((state['cols'], state['rows']), (40, 12))
        self.stop()

    def test_timeline_and_loop(self):
        self.assertIs(self.start('silent.mp4')['looping'], True)
        self.wait('frame', generation=1)
        # Progress must keep ticking while a slow consumer holds frame credit.
        positions = [self.wait('state', looping=False)['position'] for _ in range(3)]
        self.assertLess(positions[0], positions[1])
        self.assertLess(positions[1], positions[2])
        self.assertLess(positions[2] - positions[0], 1.25)
        self.send('seekto', generation=2, fraction=1)
        self.wait('end')
        self.send('loop', enabled=True)
        replay = self.wait('state', looping=True, paused=False, seeking=False, ended=False)
        self.assertLess(replay['position'], .5)
        self.send('seekto', generation=3, fraction=.8)
        near_end = self.wait('state', generation=3, seeking=False, looping=True)
        self.assertGreater(near_end['position'], 1.5)
        for _ in range(8):
            state = self.record()
            self.assertEqual(state['event'], 'state')
            self.assertFalse(state['ended'] or state['paused'])
            if state['position'] < .5:
                break
        else:
            self.fail('loop did not restart')
        self.send('pause')
        paused = self.wait('state', paused=True)
        self.send('loop', enabled=False)
        self.wait('state', looping=False, paused=True, position=paused['position'])
        self.stop()

    def check_steps(self, filename, duration):
        self.assertAlmostEqual(self.start(filename)['duration'], duration, places=2)
        self.wait('frame', generation=1)
        self.send('pause')
        self.wait('state', paused=True)
        generation = 1

        def repeat(directions, percent):
            nonlocal generation
            requests = []
            for direction in directions:
                generation += 1
                requests.append(control('step', generation=generation, direction=direction))
            self.child.stdin.write(b''.join(requests))
            state = self.wait('state', generation=generation, seeking=False, paused=True)
            self.assertAlmostEqual(state['position'], duration * percent / 100, delta=.05)

        # Hold the first frame credit across rapid presses and reversals.
        repeat([-1] * 120 + [1] * 10, 10)
        repeat([1] * 110 + [-1] * 8, 92)
        repeat([-1] * 10 + [1] * 4, 86)
        for percent in range(85, 75, -1):
            repeat([-1], percent)
        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=generation, seq=2)
        self.stop()

    def test_short_steps(self):
        # One step is 20 ms, shorter than a 24 fps frame.
        self.check_steps('silent.mp4', 2)

    def test_longer_steps(self):
        self.check_steps('sync.mkv', 10)

    def test_still_step(self):
        self.assertTrue(self.start('still.png')['still'])
        self.wait('frame')
        self.send('step', generation=2, direction=1)
        self.wait('state', generation=2, seeking=False)
        self.send('resize', generation=3, cols=30, rows=12)
        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=3)
        self.stop()

    def test_hwdec_fallback(self):
        # FFV1 has no hardware decoder. Keep presenting and accepting controls.
        ready = self.start(hwdec=True)
        self.assertEqual(ready['hwdec_requested'], 'auto-copy')
        self.assertEqual(ready['renderer'], 'sw')
        self.wait('frame', generation=1)
        self.wait('state', hwdec='no', paused=False)  # playback sample after ready
        self.send('pause')
        self.wait('state', paused=True)
        self.send('seek', generation=2, seconds=1)
        self.wait('state', generation=2, seeking=False, hwdec='no')
        self.send('resize', generation=3, cols=40, rows=12)
        self.send('credit', generation=1, seq=1)
        frame = self.wait('frame', generation=3, seq=2)
        self.assertEqual(frame['data'].count('▀'.encode()), 480)
        self.send('pause')
        self.wait('state', paused=False, hwdec='no')
        self.stop()

    def test_hwdec_h264(self):
        # Device support is optional. Exercise playback in either mode.
        ready = self.start('silent.mp4', hwdec=True)
        self.assertEqual(ready['hwdec_requested'], 'auto-copy')
        self.assertEqual(ready['renderer'], 'sw')
        self.wait('frame', generation=1)
        self.send('pause')
        paused = self.wait('state', paused=True)
        self.assertIn('hwdec', paused)
        self.send('seek', generation=2, seconds=1)
        self.wait('state', generation=2, seeking=False)
        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=2, seq=2)
        self.send('pause')
        self.wait('state', paused=False)
        self.stop()

    def test_limits_and_eof(self):
        ready = self.start(workers=100,fps=120,cells=99999)
        self.assertEqual((ready['fps'],ready['workers'],ready['cells']),(30,4,4096))
        self.wait('frame')
        self.send('resize',cols=999999,rows=999999,generation=2)
        event = self.wait('state',generation=2)
        self.assertEqual(event['cols']*event['rows'],4096)
        self.send('credit',generation=1,seq=1)
        self.wait('frame',generation=2)
        self.assertEqual(self.stop(eof=True)['video_workers'],'4')

    def test_media_end(self):
        self.start('silent.mp4',fps=5,cells=200)
        self.wait('frame')
        self.wait('end')
        self.send('seek',generation=2,seconds=-1)
        self.wait('state',generation=2,seeking=False,ended=False)
        self.send('credit',generation=1,seq=1)
        self.wait('frame',generation=2)
        self.stop()

    def test_rate(self):
        self.start(fps=6)
        times = []
        for seq in range(1, 6):
            self.wait('frame',generation=1,seq=seq)
            times.append(time.monotonic())
            self.send('credit',generation=1,seq=seq)
        self.assertGreater(times[-1] - times[0], .60)
        self.stop()

    def test_credit_during_partial_frame(self):
        fcntl.fcntl(self.child.stdout, fcntl.F_SETPIPE_SZ, 4096)
        self.start()
        self.wait('state', generation=1)
        while not self.pending.startswith(b'F '):
            if b'\n' in self.pending:
                self.assertEqual(self.record()['event'], 'state')
                continue
            self.assertTrue(select.select([self.child.stdout], [], [], 2)[0])
            chunk = os.read(self.child.stdout.fileno(), 4096)
            self.assertTrue(chunk)
            self.pending += chunk
        self.assertNotIn(b'\n', self.pending)
        self.send('credit', generation=1, seq=1)
        self.send('resize', generation=2, cols=40, rows=12)
        self.wait('frame', generation=1, seq=1)
        self.wait('state', generation=2)
        self.no_frame()
        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=2, seq=2)
        self.stop()

    def test_unread_stdout(self):
        fcntl.fcntl(self.child.stdout,fcntl.F_SETPIPE_SZ,4096)
        self.start()
        time.sleep(.3)
        self.stop(eof=True)

    def test_closed_stdout(self):
        self.assertTrue(self.start('still with spaces.jpg')['still'])
        self.wait('frame')
        self.child.stdout.close()
        self.assertEqual(self.child.wait(timeout=2),0)

    def test_bad_controls_and_files(self):
        (fixtures/'local.m3u').write_text('#EXTM3U\n'+str(fixtures/'silent.mp4')+'\n')
        (fixtures/'disguised.mp4').write_text('#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n'+str(fixtures/'silent.mp4')+'\n#EXT-X-ENDLIST\n')
        paths = ['relative','https://example.invalid/a.mp4','/dev/null',str(fixtures)]
        paths.extend(str(fixtures/p) for p in ['missing','corrupt.mp4','local.m3u','disguised.mp4'])
        lines = [control('open',path=p,cols=80,rows=24) for p in paths]
        lines += [control('open',path=p,cols=80,rows=24,hwdec=True) for p in paths]
        for bad in [dict(workers=0),dict(cells=0),dict(fps=0),dict(fps=-1),dict(fps=.5),dict(hwdec=1),dict(hwdec='auto'),dict(hwdec=None)]:
            lines.append(control('open',path=str(fixtures/'silent.mp4'),cols=80,rows=24,**bad))
        graphics = dict(kind='kitty', width=80, height=48, id=1)
        for bad in [dict(kind='unknown'), dict(width=0), dict(height=0), dict(id=0), dict(extra=True)]:
            lines.append(control('open', path=str(fixtures/'silent.mp4'), cols=80,
                                 rows=24, graphics=dict(graphics, **bad)))
        lines.extend([b'bad\n',b'x'*16385+b'\n',b'{"op":"stop","v":2}\n',control('bogus')])
        for line in lines:
            with subprocess.Popen([helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                proc.stdin.write(line)
                proc.stdin.flush()
                self.assertEqual(proc.wait(timeout=3),1,line[:100])
                self.assertEqual(json.loads(proc.stdout.read())['event'],'error')


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1],verbosity=2)
