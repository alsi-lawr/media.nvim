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
        let encode = match self.kind {
            Kind::Kitty => kitty::draw,
            Kind::Sixel => sixel::draw,
        };
        encode(src, self.id.get(), view.columns(), view.rows())
    }
}
