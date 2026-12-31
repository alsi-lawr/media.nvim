use media_nvim::cells::Surface;
use std::fmt::Write;

pub(super) fn draw(src: Surface<'_>, _id: u32, _cols: usize, _rows: usize) -> String {
    let Surface {
        width,
        height,
        stride,
        rgb0,
    } = src;
    let mut out = String::with_capacity(4096 + width * height / 4);
    write!(out, "\x1bP0;0;0q\"1;1;{width};{height}").unwrap();
    // Define the entire RGB332 palette so each frame stands alone.
    for i in 0..256 {
        let r = (i >> 5) * 100 / 7;
        let g = ((i >> 2) & 7) * 100 / 7;
        let b = (i & 3) * 100 / 3;
        write!(out, "#{i};2;{r};{g};{b}").unwrap();
    }

    // Each colour plane holds one six-bit vertical mask per column.
    let mut planes = vec![0u8; 256 * width];
    for y in (0..height).step_by(6) {
        let mut ends = [0; 256];
        for bit in 0..(height - y).min(6) {
            let offset = (y + bit) * stride;
            let row = &rgb0[offset..offset + width * 4];
            for (x, p) in row.as_chunks::<4>().0.iter().enumerate() {
                let i = usize::from((p[0] & 0xe0) | ((p[1] >> 3) & 0x1c) | (p[2] >> 6));
                planes[i * width + x] |= 1 << bit;
                ends[i] = ends[i].max(x + 1);
            }
        }

        if y != 0 {
            out.push('-');
        }
        let mut first = true;
        for (i, end) in ends.into_iter().enumerate() {
            if end == 0 {
                continue;
            }
            if !first {
                out.push('$');
            }
            first = false;
            write!(out, "#{i}").unwrap();
            let plane = &mut planes[i * width..i * width + end];
            for run in plane.chunk_by(|a, b| a == b) {
                let glyph = char::from(b'?' + run[0]);
                if run.len() > 3 {
                    write!(out, "!{}{glyph}", run.len()).unwrap();
                } else {
                    out.extend(std::iter::repeat_n(glyph, run.len()));
                }
            }
            plane.fill(0);
        }
    }
    out.push_str("\x1b\\");
    // Each nonzero mask costs at most one byte plus a preceding gap (!640?).
    // At 640×384, 6 bytes/pixel + 5 bytes/plane/band + palette fits the record.
    debug_assert!(out.len() + 64 <= 2_097_152);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame(width: usize, height: usize, stride: usize, rgb0: &[u8]) -> String {
        draw(
            Surface {
                width,
                height,
                stride,
                rgb0,
            },
            0,
            1,
            1,
        )
    }

    #[test]
    fn opaque_palette_and_partial_band_ignore_padding() {
        let mut pixels = [255, 0, 0, 10, 0, 0, 255, 13, 255, 255, 255, 9].repeat(6);
        pixels.extend([0, 255, 0, 0, 255, 0, 0, 10, 255, 255, 255, 9]);
        let out = frame(2, 7, 12, &pixels);
        assert!(out.starts_with("\x1bP0;0;0q\"1;1;2;7#0;2;0;0;0#"));
        assert!(out.contains("#3;2;0;0;100#"));
        assert!(out.contains("#28;2;0;100;0#"));
        assert!(out.contains("#224;2;100;0;0#"));
        assert!(out.ends_with("#255;2;100;100;100#3?~$#224~-#28@$#224?@\x1b\\"));
    }

    #[test]
    fn shorter_rows_preserve_the_right_edge_and_clear_it_before_the_next_band() {
        let red = [255, 0, 0, 0];
        let blue = [0, 0, 255, 0];
        let mut pixels = vec![red, red];
        pixels.extend([red, blue].repeat(5));
        pixels.extend([blue, blue].repeat(5));
        pixels.extend([blue, red]);

        // The right column is red only on the first and last scanlines.
        let out = frame(2, 12, 8, pixels.as_flattened());
        assert!(out.ends_with("#3?}$#224~@-#3~^$#224?_\x1b\\"));
    }

    #[test]
    fn single_pixel_and_full_width_runs() {
        assert!(frame(1, 1, 4, &[0; 4]).ends_with("#0@\x1b\\"));
        assert!(frame(640, 6, 2560, &[255; 640 * 6 * 4]).ends_with("#255!640~\x1b\\"));
    }

    #[test]
    fn dense_colour_changes_fit_one_record() {
        let mut pixels = Vec::with_capacity(640 * 384 * 4);
        for i in 0..640 * 384 {
            let index = (i + i / 640) as u8;
            pixels.extend([index, index << 3, index << 6, 0]);
        }
        let out = frame(640, 384, 2560, &pixels);
        assert!(out.len() + 64 <= 2_097_152);
        assert!(!out.contains(['\r', '\n', '\0', '\t']));
        assert_eq!(out.matches('-').count(), 63);
    }
}
