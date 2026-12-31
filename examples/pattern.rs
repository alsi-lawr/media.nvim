//! One static image, moving stripe with all palette pairs, then a smaller repaint.
use media_nvim::cells::{DEFAULT_CELLS, Surface, Viewport};

fn main() {
    for n in 0..=61 {
        let (w, h) = if n == 61 { (41, 13) } else { (80, 24) };
        let viewport = Viewport::fit(w, h, DEFAULT_CELLS).unwrap();
        let mut data = Vec::new();
        for y in 0..h * 2 {
            for x in 0..w {
                let pair = (y / 2 * w + x + n * 311) % 4096;
                let color = if y % 2 == 0 { pair / 64 } else { pair % 64 } as u8;
                let rgb = if n == 0 || n == 61 {
                    if y % 2 == 0 { [255, 0, 0] } else { [0, 0, 255] }
                } else if (x + n) % 80 < 8 {
                    [255; 3]
                } else {
                    [color / 16 * 85, color / 4 % 4 * 85, color % 4 * 85]
                };
                data.extend_from_slice(&rgb);
                data.push(0);
            }
        }
        println!(
            "{}",
            viewport
                .draw(Surface {
                    width: w as usize,
                    height: 2 * h as usize,
                    stride: 4 * w as usize,
                    rgb0: &data
                })
                .unwrap()
        );
    }
}
