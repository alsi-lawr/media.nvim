"""Run with python3 tests/bridge.py path/to/media-nvim path/to/fixtures."""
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
MAX_NATIVE = 8 * 1024 * 1024
MAX_CELLS = 65_536
MAX_CELL_DRAWING = 32 + MAX_CELLS * 48


def control(op, **fields):
    return json.dumps(dict(v=1, op=op, **fields)).encode() + b'\n'


class Bridge(unittest.TestCase):
    def setUp(self):
        self.child = subprocess.Popen([helper], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            env=dict(os.environ, MEDIA_NVIM_NULL_AUDIO='1', MEDIA_NVIM_STATS='1'))
        self.pending = bytearray()
        self.max_drawing = MAX_CELL_DRAWING

    def tearDown(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.communicate(timeout=2)

    def send(self, op, **fields):
        self.child.stdin.write(control(op, **fields))

    def record(self, timeout=3):
        deadline = time.monotonic() + timeout
        offset = 0
        while self.pending.find(b'\n', offset) == -1:
            if not select.select([self.child.stdout], [], [], max(0, deadline-time.monotonic()))[0]:
                raise TimeoutError(self.pending[:100])
            chunk = os.read(self.child.stdout.fileno(), 4096)
            if not chunk:
                self.fail(self.child.stderr.read())
            offset = len(self.pending)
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
                self.assertLessEqual(len(line)+1, MAX_CELL_DRAWING + 64)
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
        self.assertIs(ready['sixel_scale'], True)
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

    def test_still_resize(self):
        self.assertTrue(self.start('still.png', cells=MAX_CELLS)['still'])
        original = self.wait('frame', generation=1, seq=1)
        for generation, (cols, rows) in enumerate([(20, 6), (400, 120), (80, 24)], 2):
            self.send('resize', cols=cols, rows=rows, generation=generation)
            self.wait('state', generation=generation, cols=cols, rows=rows)
            self.send('credit', generation=generation-1, seq=generation-1)
            data = self.wait('frame', generation=generation, seq=generation)['data']
            self.assertEqual(data.count('▀'.encode()), cols * rows)
            # The red top and blue bottom of the fixture must both be visible.
            self.assertIn(b'38;2;255;0;0;48;2;255;0;0m', data)
            self.assertIn(b'38;2;0;0;255;48;2;0;0;255m', data)
        self.assertEqual(data, original['data'])
        self.stop()

    def test_paused_timeline_and_resize(self):
        self.assertIs(self.start(cells=MAX_CELLS)['timeline'], True)
        self.wait('frame', generation=1)
        self.send('pause')
        self.wait('state', paused=True)
        self.child.stdin.write(b''.join(control('seekto', fraction=f, generation=i)
                                       for i, f in enumerate([.2, .8, .425], 2)))
        paused = self.wait('state', generation=4, seeking=False, paused=True)
        self.assertAlmostEqual(paused['position'], 4.25, delta=.05)
        self.send('credit', generation=1, seq=1)
        original = self.wait('frame', generation=4, seq=2)
        # Keep the previous credit while the viewport changes rapidly.
        sizes = [(20, 6), (160, 48), (80, 24), (320, 96), (400, 120)]
        self.child.stdin.write(b''.join(control('resize', generation=i, cols=w, rows=h)
                                       for i, (w, h) in enumerate(sizes, 5)))
        resized = self.wait('state', generation=9, paused=True, cols=400, rows=120)
        self.assertEqual(resized['position'], paused['position'])
        self.send('resize', generation=8, cols=40, rows=12)
        self.send('credit', generation=9, seq=2)
        self.no_frame()
        self.send('credit', generation=4, seq=2)
        larger = self.wait('frame', generation=9, seq=3)
        self.assertEqual(larger['data'].count('▀'.encode()), 400 * 120)
        self.send('resize', generation=10, cols=80, rows=24)
        self.send('credit', generation=9, seq=3)
        self.assertEqual(self.wait('frame', generation=10)['data'], original['data'])
        self.send('seekto', generation=11, fraction=.7)
        self.send('resize', generation=12, cols=40, rows=12)
        self.send('seekto', generation=13, fraction=0)
        state = self.wait('state', generation=13, paused=True, seeking=False)
        self.assertAlmostEqual(state['position'], 0, delta=.05)
        self.assertEqual((state['cols'], state['rows']), (40, 12))
        self.send('credit', generation=10, seq=4)
        final = self.wait('frame', generation=13, seq=5)
        self.assertEqual(final['data'].count('▀'.encode()), 40 * 12)
        self.stop()

    def test_volume(self):
        ready = self.start()
        self.assertIs(ready['volume'], True)
        self.assertEqual(ready['audio'], 'null')
        self.wait('frame', generation=1, seq=1)
        self.send('pause')
        self.wait('state', paused=True, volume=100)
        self.send('seekto', generation=2, fraction=.4)
        paused = self.wait('state', paused=True, seeking=False, generation=2)
        self.assertAlmostEqual(paused['position'], 4, delta=.05)

        # Keep frame credit outstanding while changing the player's software gain.
        for direction, count, expected in [(-1, 1, 95), (-1, 24, 0), (1, 1, 5), (1, 24, 100)]:
            self.child.stdin.write(control('volume', direction=direction) * count)
            state = self.wait('state', generation=2, paused=True, seeking=False, volume=expected)
            self.assertIs(type(state['volume']), int)
            self.assertEqual(state['position'], paused['position'])
        self.send('credit', generation=1, seq=1)
        self.wait('frame', generation=2, seq=2)
        self.send('pause')
        self.wait('state', paused=False, volume=100)
        self.send('volume', direction=-1)
        playing = self.wait('state', generation=2, paused=False, seeking=False, volume=95)
        self.assertGreaterEqual(playing['position'], paused['position'])
        self.stop()

    def test_still_ignores_volume(self):
        self.assertTrue(self.start('still.png')['still'])
        self.wait('frame')
        self.send('volume', direction=-1)
        self.wait('state', generation=1, volume=100)
        self.stop()

    def test_play_at_end_restarts_video(self):
        self.start('silent.mp4')
        self.wait('frame', generation=1)
        self.send('seekto', generation=2, fraction=1)
        self.wait('end')
        self.send('pause')
        state = self.wait('state', paused=False, ended=False, seeking=False)
        self.assertLess(state['position'], .5)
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
        self.assertEqual((ready['fps'],ready['workers'],ready['cells']),(30,4,MAX_CELLS))
        self.wait('frame')
        self.send('resize',cols=999999,rows=999999,generation=2)
        event = self.wait('state',generation=2)
        self.assertEqual(event['cols']*event['rows'],MAX_CELLS)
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
