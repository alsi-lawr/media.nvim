use base64::{Engine, engine::general_purpose::STANDARD};
use media_nvim::cells::Surface;
use std::fmt::Write;

// Each RGB triple fills exactly four base64 bytes of Kitty's 4096-byte payload.
const CHUNK_PIXELS: usize = 4096 / 4;

pub(super) fn draw(src: Surface<'_>, id: u32, cols: usize, rows: usize) -> String {
    let count = src.width * src.height;
    let mut pixels = src
        .rgb0
        .chunks_exact(src.stride)
        .take(src.height)
        .flat_map(|row| row[..src.width * 4].as_chunks::<4>().0);
    let mut out = String::with_capacity(count * 4 + count.div_ceil(CHUNK_PIXELS) * 16 + 96);
    write!(
        out,
        "\x1b_Ga=T,f=24,t=d,i={id},p=1,s={},v={},c={cols},r={rows},C=1,",
        src.width, src.height
    )
    .unwrap();

    let mut chunk = [0; CHUNK_PIXELS * 3];
    for start in (0..count).step_by(CHUNK_PIXELS) {
        if start != 0 {
            out.push_str("\x1b_G");
        }
        let left = count - start;
        let rgb = &mut chunk[..left.min(CHUNK_PIXELS) * 3];
        for (dst, pixel) in rgb.as_chunks_mut::<3>().0.iter_mut().zip(pixels.by_ref()) {
            dst.copy_from_slice(&pixel[..3]);
        }
        out.push_str(if left > CHUNK_PIXELS {
            "q=2,m=1;"
        } else {
            "q=2,m=0;"
        });
        STANDARD.encode_string(rgb, &mut out);
        out.push_str("\x1b\\");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chunked_rgb_round_trip() {
        for (width, height) in [(5, 2), (32, 32), (205, 5), (640, 384)] {
            let stride = width * 4 + 8;
            let mut rgb0 = vec![0xff; stride * height];
            let mut expected = Vec::new();
            for (y, row) in rgb0.chunks_exact_mut(stride).enumerate() {
                for x in 0..width {
                    let pixel = [x as u8, y as u8, (x + y) as u8];
                    row[x * 4..x * 4 + 3].copy_from_slice(&pixel);
                    expected.extend_from_slice(&pixel);
                }
            }
            let src = Surface {
                width,
                height,
                stride,
                rgb0: &rgb0,
            };
            let frame = draw(src, 77, 80, 24);
            assert!(frame.len() + 64 <= 2_097_152);
            assert!(!frame.contains(['\n', '\r', '\t', '\0']));
            let mut decoded = Vec::new();
            let parts = frame.strip_suffix("\x1b\\").unwrap().split("\x1b\\");
            for (index, part) in parts.enumerate() {
                let (header, data) = part
                    .strip_prefix("\x1b_G")
                    .unwrap()
                    .split_once(';')
                    .unwrap();
                let more = expected.len() - decoded.len() > 3072;
                let control = if more { "q=2,m=1" } else { "q=2,m=0" };
                if index == 0 {
                    assert_eq!(
                        header,
                        format!(
                            "a=T,f=24,t=d,i=77,p=1,s={width},v={height},c=80,r=24,C=1,{control}"
                        )
                    );
                } else {
                    assert_eq!(header, control);
                }
                assert!((1..=4096).contains(&data.len()));
                decoded.extend(STANDARD.decode(data).unwrap());
            }
            assert_eq!(decoded, expected);
        }
    }
}
