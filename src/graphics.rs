mod kitty;
mod sixel;

use crate::Result;
use media_nvim::cells::{Surface, Viewport};
use media_nvim::engine::Size;
use serde::Deserialize;
use std::num::NonZeroU32;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Kind {
    Kitty,
    Sixel,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Graphics {
    kind: Kind,
    width: NonZeroU32,
    height: NonZeroU32,
    display_width: Option<NonZeroU32>,
    display_height: Option<NonZeroU32>,
    id: NonZeroU32,
}

impl Graphics {
    pub(super) fn size(self) -> Result<Size> {
        Size::new(
            self.width.get().min(640) as usize,
            self.height.get().min(384) as usize,
        )
    }

    pub(super) fn draw(self, src: Surface<'_>, view: Viewport) -> String {
        match self.kind {
            Kind::Kitty => kitty::draw(src, self.id.get(), view.columns(), view.rows()),
            Kind::Sixel => {
                let width = self
                    .display_width
                    .map_or(src.width, |x| x.get().min(4096) as usize);
                let height = self
                    .display_height
                    .map_or(src.height, |y| y.get().min(2304) as usize);
                sixel::draw(src, width, height)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sixel_display_size_is_independent_of_source_size() {
        let graphics: Graphics = serde_json::from_str(
            r#"{"kind":"sixel","width":1,"height":1,"display_width":9999,"display_height":9999,"id":1}"#,
        ).unwrap();
        let src = Surface {
            width: 1,
            height: 1,
            stride: 4,
            rgb0: &[0; 4],
        };
        let frame = graphics.draw(src, Viewport::fit(80, 24, 1920).unwrap());
        assert!(frame.starts_with("\x1bP0;0;0q\"1;1;4096;2304#"));
        assert_eq!(frame.matches("#0!4096~").count(), 384);
    }
}
