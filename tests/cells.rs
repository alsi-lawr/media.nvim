use media_nvim::cells::{DEFAULT_CELLS, MAX_CELLS, Surface, Viewport};

fn render(columns: u32, rows: u32, width: usize, height: usize, rgb0: &[u8]) -> String {
    Viewport::fit(columns, rows, DEFAULT_CELLS)
        .unwrap()
        .draw(Surface {
            width,
            height,
            stride: width * 4,
            rgb0,
        })
        .unwrap()
}

#[test]
fn golden_runs_and_last_cell() {
    let data = [[255, 0, 0, 10, 255, 0, 0, 13], [0, 0, 255, 9, 0, 0, 255, 0]]
        .concat()
        .repeat(2);
    assert_eq!(
        render(2, 2, 2, 4, &data),
        "\x1b[?7l\x1b[0m\x1b[2J\x1b[1;1H\x1b[38;2;255;0;0;48;2;0;0;255m▀▀\x1b[2;1H▀▀\x1b[0m\x1b[H\x1b[?7h"
    );
}

#[test]
fn odd_fit_and_padded_stride() {
    let viewport = Viewport::fit(3, 1, 3).unwrap();
    let drawing = viewport
        .draw(Surface {
            width: 1,
            height: 2,
            stride: 8,
            rgb0: &[0, 240, 0, 13, 10, 9, 0, 0, 78, 0, 179, 0, 0, 0, 0, 0],
        })
        .unwrap();
    assert_eq!(
        drawing,
        "\x1b[?7l\x1b[0m\x1b[2J\x1b[1;1H\x1b[38;2;0;0;0;48;2;0;0;0m▀\x1b[38;2;0;255;0;48;2;85;0;170m▀\x1b[38;2;0;0;0;48;2;0;0;0m▀\x1b[0m\x1b[H\x1b[?7h"
    );
    assert!(render(1, 1, 3, 1, &[255; 12]).contains("255;255;255;48;2;0;0;0m▀"));
}

#[test]
fn large_display_uses_the_requested_grid() {
    let v = Viewport::fit(400, 120, 65_536).unwrap();
    assert_eq!((v.columns(), v.rows()), (400, 120));
    let default = Viewport::fit(400, 120, DEFAULT_CELLS).unwrap();
    assert_eq!((default.columns(), default.rows()), (80, 24));
}

#[test]
fn bounded_for_oversized_and_strip_viewports() {
    assert_eq!(
        Viewport::fit(8000, 2400, DEFAULT_CELLS),
        Viewport::fit(80, 24, DEFAULT_CELLS)
    );
    assert!(Viewport::fit(1, 1, MAX_CELLS + 1).is_err());
    for (w, h) in [
        (1, u32::MAX),
        (u32::MAX, 1),
        (4097, 16),
        (31, 2049),
        (u32::MAX, u32::MAX),
        (1, 1),
        (81, 25),
    ] {
        let v = Viewport::fit(w, h, MAX_CELLS).unwrap();
        let count = v.columns() * v.rows();
        assert!((1..=4096).contains(&v.columns()));
        assert!((1..=2048).contains(&v.rows()));
        assert!(count <= MAX_CELLS);
        let data = [[255; 4], [170; 4]].concat().repeat(count);
        let out = v
            .draw(Surface {
                width: v.columns(),
                height: v.rows() * 2,
                stride: v.columns() * 4,
                rgb0: &data,
            })
            .unwrap();
        assert_eq!(out.matches('▀').count(), count);
        assert!(out.len() <= 32 + 48 * count);
        assert!(!out.contains(['\r', '\n', '\0', '\t']));
    }
}
