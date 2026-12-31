//! Fixed ANSI vocabulary and at most 64 × 64 highlight pairs.
use std::fmt::Write;

pub const DEFAULT_CELLS: usize = 80 * 24;
pub const MAX_CELLS: usize = 65_536;
pub const MAX_DRAWING: usize = 32 + MAX_CELLS * 48;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Viewport {
    columns: usize,
    rows: usize,
}

pub struct Surface<'a> {
    pub width: usize,
    pub height: usize,
    pub stride: usize,
    pub rgb0: &'a [u8],
}

impl Viewport {
    /// Bound strip shapes too, so addresses and both axes stay bounded.
    pub fn fit(columns: u32, rows: u32, budget: usize) -> Result<Self, &'static str> {
        if columns == 0 || rows == 0 || !(1..=MAX_CELLS).contains(&budget) {
            return Err("invalid viewport or cell budget");
        }
        let scale = (budget as f64 / (columns as f64 * rows as f64))
            .sqrt()
            .min(1.);
        // The render surface supports 4096 pixels per axis and two pixels per row.
        let columns = ((columns as f64 * scale) as usize).clamp(1, budget.min(4096));
        let rows = ((rows as f64 * scale) as usize).clamp(1, (budget / columns).min(2048));
        Ok(Self { columns, rows })
    }

    pub fn columns(self) -> usize {
        self.columns
    }
    pub fn rows(self) -> usize {
        self.rows
    }

    pub fn draw(self, src: Surface<'_>) -> Result<String, &'static str> {
        let Surface {
            width,
            height,
            stride,
            rgb0,
        } = src;
        if width == 0 || height == 0 || width > stride / 4 || height > rgb0.len() / stride {
            return Err("invalid RGB surface");
        }
        // Two square samples per cell. A pre-fitted surface passes through 1:1.
        let scale = (self.columns as f64 / width as f64).min(2. * self.rows as f64 / height as f64);
        let w = ((width as f64 * scale).round() as usize).clamp(1, self.columns);
        let h = ((height as f64 * scale).round() as usize).clamp(1, self.rows * 2);
        let left = (self.columns - w) / 2;
        let top = (self.rows * 2 - h) / 2;
        let sample = |x: usize, y: usize| -> [u8; 3] {
            if x < left || x >= left + w || y < top || y >= top + h {
                return [0; 3];
            }
            let sx = ((x - left) as f64 * width as f64 / w as f64) as usize;
            let sy = ((y - top) as f64 * height as f64 / h as f64) as usize;
            let i = sy * stride + sx * 4;
            [rgb0[i], rgb0[i + 1], rgb0[i + 2]].map(|v| ((v as u16 + 42) / 85 * 85) as u8)
        };
        let mut out = String::with_capacity(self.columns * self.rows * 16);
        // Disable auto-wrap before touching the bottom-right cell. Erase
        // the old extent so a smaller repaint cannot leave debris.
        out.push_str("\x1b[?7l\x1b[0m\x1b[2J");
        let mut last = None;
        for row in 0..self.rows {
            write!(out, "\x1b[{};1H", row + 1).unwrap();
            for x in 0..self.columns {
                let pair = (sample(x, row * 2), sample(x, row * 2 + 1));
                if last != Some(pair) {
                    let ([r, g, b], [br, bg, bb]) = pair;
                    write!(out, "\x1b[38;2;{r};{g};{b};48;2;{br};{bg};{bb}m").unwrap();
                    last = Some(pair);
                }
                out.push('▀');
            }
        }
        out.push_str("\x1b[0m\x1b[H\x1b[?7h");
        debug_assert!(out.len() <= MAX_DRAWING);
        Ok(out)
    }
}
