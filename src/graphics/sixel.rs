use media_nvim::cells::Surface;
use std::fmt::Write;

fn run(out: &mut String, mask: u8, length: usize) {
    let glyph = char::from(b'?' + mask);
    if length > 3 {
        write!(out, "!{length}{glyph}").unwrap();
    } else {
        out.extend(std::iter::repeat_n(glyph, length));
    }
}

pub(super) fn draw(src: Surface<'_>, width: usize, height: usize) -> String {
    let mut out = String::with_capacity(4096 + src.width * height / 4);
    write!(out, "\x1bP0;0;0q\"1;1;{width};{height}").unwrap();
    // Define the entire RGB332 palette so each frame stands alone.
    for i in 0..256 {
        let r = (i >> 5) * 100 / 7;
        let g = ((i >> 2) & 7) * 100 / 7;
        let b = (i & 3) * 100 / 3;
        write!(out, "#{i};2;{r};{g};{b}").unwrap();
    }

    // Invert nearest-neighbour sampling so each source column emits one span.
    let edges: Vec<_> = (0..=src.width)
        .map(|x| (x * width).div_ceil(src.width))
        .collect();
    let mut planes: [Vec<(usize, u8)>; 256] = std::array::from_fn(|_| Vec::new());
    for y in (0..height).step_by(6) {
        let mut offsets = [0; 6];
        let offsets = &mut offsets[..(height - y).min(6)];
        for (bit, offset) in offsets.iter_mut().enumerate() {
            *offset = (y + bit) * src.height / height * src.stride;
        }
        for x in 0..src.width {
            if edges[x] == edges[x + 1] {
                continue;
            }
            for (bit, offset) in offsets.iter().enumerate() {
                let p = &src.rgb0[offset + x * 4..];
                let i = usize::from((p[0] & 0xe0) | ((p[1] >> 3) & 0x1c) | (p[2] >> 6));
                let plane = &mut planes[i];
                if let Some((column, mask)) = plane.last_mut()
                    && *column == x
                {
                    *mask |= 1 << bit;
                } else {
                    plane.push((x, 1 << bit));
                }
            }
        }

        if y != 0 {
            out.push('-');
        }
        let mut first = true;
        for (i, plane) in planes.iter_mut().enumerate() {
            if plane.is_empty() {
                continue;
            }
            if !first {
                out.push('$');
            }
            first = false;
            write!(out, "#{i}").unwrap();
            let mut cursor = 0;
            for group in plane.chunk_by(|a, b| a.0 + 1 == b.0 && a.1 == b.1) {
                let (x, mask) = group[0];
                run(&mut out, 0, edges[x] - cursor);
                cursor = edges[x + group.len()];
                run(&mut out, mask, cursor - edges[x]);
            }
            plane.clear();
        }
    }
    out.push_str("\x1b\\");
    // Each source row occurs once plus at most one repeat per band boundary.
    // 640 × (384 + 383) masks at 12 bytes with gap, plus 256 × 384 selectors.
    debug_assert!(out.len() + 64 <= 8 * 1024 * 1024);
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
            width,
            height,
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
    fn fractional_zoom_crosses_a_band_boundary() {
        let red = [255, 0, 0, 0];
        let blue = [0, 0, 255, 0];
        let pixels = [red, blue, blue, red];
        let src = Surface {
            width: 2,
            height: 2,
            stride: 8,
            rgb0: pixels.as_flattened(),
        };
        // The first column covers five pixels, the first row covers four.
        let out = draw(src, 9, 7);
        assert!(out.ends_with("#3!5o!4N$#224!5N!4o-#3!5@$#224!5?!4@\x1b\\"));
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

        for (width, height) in [
            (3840, 2160),
            (4096, 2304),
            (4095, 2299),
            (1, 2304),
            (4096, 1),
        ] {
            let src = Surface {
                width: 640,
                height: 384,
                stride: 2560,
                rgb0: &pixels,
            };
            let out = draw(src, width, height);
            assert!(out.len() + 64 <= 8 * 1024 * 1024);
            assert_eq!(out.matches('-').count(), height.div_ceil(6) - 1);
        }
    }
}
