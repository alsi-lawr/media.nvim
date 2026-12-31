use media_nvim::engine::{DEFAULT_WORKERS, Decoder, Engine, Event, Frame, Size};
use std::path::PathBuf;
use std::thread::sleep;
use std::time::{Duration, Instant};

fn path(file: &str) -> PathBuf {
    PathBuf::from(std::env::var_os("MEDIA_FIXTURES").expect("run tests/fixtures.sh first"))
        .join(file)
}

fn size() -> Size {
    Size::new(81, 55).unwrap()
}

fn wait(engine: &mut Engine, mut ready: impl FnMut(&Engine, Option<Event>) -> bool) {
    let start = Instant::now();
    loop {
        let event = engine.poll().unwrap();
        let idle = event.is_none();
        if ready(engine, event) {
            return;
        }
        assert!(
            start.elapsed() < Duration::from_secs(4),
            "timeout {:?}",
            engine.stats()
        );
        if idle {
            sleep(Duration::from_millis(3));
        }
    }
}

fn frame(engine: &mut Engine) -> Frame {
    let mut latest = None;
    wait(engine, |e, _| {
        latest = e.take_frame();
        latest.is_some()
    });
    latest.unwrap()
}

fn open(file: &str) -> (Engine, Frame) {
    let start = Instant::now();
    let mut engine = Engine::open(
        &path(file),
        size(),
        DEFAULT_WORKERS,
        Decoder::Software,
        true,
    )
    .unwrap();
    let first = frame(&mut engine);
    eprintln!(
        "{file} first frame {:?}, hwdec {:?}, workers {:?}, audio {:?}, vo {:?}",
        start.elapsed(),
        engine.property(c"hwdec-current"),
        engine.property(c"vd-lavc-threads"),
        engine.property(c"current-ao"),
        engine.property(c"current-vo")
    );
    assert_eq!(engine.property(c"vd-lavc-threads").as_deref(), Some("1"));
    assert_eq!(engine.property(c"hwdec").as_deref(), Some("no"));
    assert_eq!(engine.property(c"current-vo").as_deref(), Some("libmpv"));
    (engine, first)
}

fn close(engine: Engine) {
    let start = Instant::now();
    drop(engine);
    eprintln!("shutdown {:?}", start.elapsed());
    assert!(start.elapsed() < Duration::from_secs(2));
}

fn position(engine: &Engine) -> f64 {
    engine.property(c"time-pos").unwrap().parse().unwrap()
}

#[test]
fn bounds() {
    assert!(Size::new(0, 1).is_err());
    assert!(Size::new(usize::MAX, 1).is_err());
    let input = std::env::current_exe().unwrap();
    for workers in [0, 5] {
        let result = Engine::open(&input, size(), workers, Decoder::Software, true);
        assert_eq!(
            result.err().as_deref(),
            Some("invalid decoder worker count")
        );
    }
}

fn check_still(file: &str) {
    let (mut engine, first) = open(file);
    assert_eq!(first.stride, 384);
    assert_eq!(first.rgb0().as_ptr().align_offset(64), 0);
    let pixel = |y| &first.rgb0()[first.stride * y + 40..first.stride * y + 43];
    assert!(pixel(5)[0] > 230 && pixel(5)[2] < 20, "{:?}", pixel(5));
    assert!(pixel(49)[2] > 230 && pixel(49)[0] < 20, "{:?}", pixel(49));
    sleep(Duration::from_millis(5200));
    assert_ne!(engine.property(c"eof-reached").as_deref(), Some("yes"));
    engine.resize(Size::new(151, 50).unwrap());
    let resized = frame(&mut engine);
    assert_eq!(resized.width(), 151);
    assert_eq!(&resized.rgb0()[..3], &[0, 0, 0]);
    assert!(resized.rgb0()[75 * 4 + 5 * resized.stride] > 230);
    close(engine);
}

#[test]
#[ignore]
fn png() {
    check_still("still.png");
}
#[test]
#[ignore]
fn jpeg() {
    check_still("still with spaces.jpg");
}

fn wait_end(engine: &mut Engine) {
    let (mut ended, mut paused) = (false, false);
    wait(engine, |_, event| {
        ended |= event == Some(Event::Ended(true));
        paused |= event == Some(Event::Paused(true));
        ended && paused
    });
}

fn timed(file: &str) {
    let (mut engine, _) = open(file);
    let start = Instant::now();
    sleep(Duration::from_millis(800));
    assert!((position(&engine) - start.elapsed().as_secs_f64()).abs() < 0.25);
    assert!(engine.stats().replaced > 1);
    wait_end(&mut engine);
    assert!((start.elapsed().as_secs_f64() - 2.0).abs() < 0.4);
    let last = frame(&mut engine);
    engine.resize(size());
    let repaint = frame(&mut engine);
    for y in 0..last.height() {
        for x in 0..last.width() {
            let i = y * last.stride + 4 * x;
            assert_eq!(&last.rgb0()[i..i + 3], &repaint.rgb0()[i..i + 3]);
        }
    }
    engine.seek(-1.0).unwrap();
    frame(&mut engine);
    assert!(position(&engine) < 1.2);
    close(engine);
}

#[test]
#[ignore]
fn silent() {
    timed("silent.mp4");
}
#[test]
#[ignore]
fn variable() {
    timed("variable.mkv");
}

#[test]
#[ignore]
fn audio() {
    let (mut engine, _) = open("sync.mkv");
    assert_eq!(engine.property(c"current-ao").as_deref(), Some("null"));
    sleep(Duration::from_millis(900));
    engine.pause(true).unwrap();
    let paused = position(&engine);
    assert!((paused - 0.9).abs() < 0.25);
    sleep(Duration::from_millis(200));
    assert_eq!(paused, position(&engine));
    for delta in [2.0, -1.0, 3.0, -2.0] {
        let target = position(&engine) + delta;
        engine.seek(delta).unwrap();
        assert!(engine.take_frame().is_none());
        frame(&mut engine);
        assert!((position(&engine) - target).abs() < 0.1);
    }
    engine.resize(Size::new(91, 51).unwrap());
    assert_eq!(frame(&mut engine).width(), 91);
    engine.pause(false).unwrap();
    sleep(Duration::from_millis(300));
    assert!(position(&engine) > paused + 2.1);
    engine.seek(6.0).unwrap();
    wait_end(&mut engine);
    assert_eq!(engine.property(c"pause").as_deref(), Some("yes"));
    engine.seek(-3.0).unwrap();
    frame(&mut engine);
    assert!(position(&engine) < 7.2);
    close(engine);
}

#[test]
#[ignore]
fn corrupt() {
    let mut engine =
        Engine::open(&path("corrupt.mp4"), size(), 2, Decoder::Software, true).unwrap();
    let start = Instant::now();
    while engine.poll().is_ok() {
        assert!(start.elapsed() < Duration::from_secs(3));
        sleep(Duration::from_millis(5));
    }
    close(engine);
}

#[test]
#[ignore]
fn alpha() {
    let (engine, first) = open("alpha.png");
    let pixel = |y| &first.rgb0()[y * first.stride + 80..y * first.stride + 83];
    assert_eq!(pixel(5), &[0, 0, 255]);
    assert_eq!(pixel(45), &[0, 0, 0]);
    close(engine);
}
