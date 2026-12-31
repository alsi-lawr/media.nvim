local api = vim.api
local M = {}

function M.select(mode, id, group, apply)
  local uis = api.nvim_list_uis()
  if mode == 'cell' or #uis ~= 1 or not uis[1].stdout_tty then return apply('cell') end
  if vim.env.TMUX or vim.env.STY or vim.env.TERM_PROGRAM == 'Apple_Terminal' then
    return apply('cell')
  end

  -- DA1 advertises SIXEL as feature 4. Give a correlated Kitty reply priority.
  local fallback = 'cell'
  local query = ''
  if mode ~= 'sixel' then query = ('\027_Ga=q,i=%d,s=1,v=1,f=24,t=d;AAAA\027\\'):format(id) end
  -- XTGETXRES returns maxGraphicSize as hex-encoded text before DA1.
  local limit
  local resource = '6D61784772617068696353697A65'
  if mode ~= 'kitty' and vim.env.XTERM_VERSION then
    limit = { width = 1000, height = 1000 }
    query = query .. '\027P+Q' .. resource .. '\027\\'
  end
  if mode ~= 'kitty' then query = query .. '\027[c' end
  vim.tty.request(query, {
    chan = uis[1].chan, group = group, timeout = 150,
    on_timeout = function() apply(fallback, limit) end,
  }, function(reply)
    local hex = limit and reply:match('^\027P1%+R' .. resource .. '=(%x+)')
    if hex and #hex <= 24 then
      local size = hex:gsub('%x%x', function(pair) return string.char(tonumber(pair, 16)) end)
      local w, h = size:match('^(%d+)x(%d+)$')
      if w and tonumber(w) > 0 and tonumber(h) > 0 then
        limit.width, limit.height = tonumber(w), tonumber(h)
      end
    end
    local image = reply:match('^\027_G[^;]*i=(%d+)[^;]*;OK')
    if mode ~= 'sixel' and tonumber(image) == id then
      vim.schedule(function() apply('kitty') end)
      return true
    end
    local features = reply:match('^\027%[%?([%d;]+)c')
    if mode ~= 'kitty' and features and (';' .. features .. ';'):find(';4;', 1, true) then
      fallback = 'sixel'
      if mode == 'sixel' then
        vim.schedule(function() apply('sixel', limit) end)
        return true
      end
    end
  end)
end

-- Linux TIOCGWINSZ includes pixel dimensions when the terminal supplies them.
local function cell_size()
  local ok, ffi = pcall(require, 'ffi')
  if ok and ffi.os == 'Linux' then
    ffi.cdef('int ioctl(int fd, unsigned long request, ...);')
    local size = ffi.new('unsigned short[4]')
    local status = ffi.C.ioctl(1, 0x5413, size)
    if status == 0 and size[0] > 0 and size[1] > 0 and size[2] >= size[1] and size[3] >= size[0] then
      return math.floor(size[2] / size[1]), math.floor(size[3] / size[0])
    end
  end
  return 8, 16
end

function M.area(kind, id, box, sixel_scale, limit)
  if kind == 'cell' then return end
  local cw, ch = cell_size()
  local w, h = box.width * cw, box.height * ch
  local x, y = box.col, box.row
  if kind == 'sixel' then
    local max_w, max_h = sixel_scale and 4096 or 640, sixel_scale and 2304 or 384
    if limit then max_w, max_h = math.min(max_w, limit.width), math.min(max_h, limit.height) end
    local fit = math.min(1, max_w / w, max_h / h)
    w, h = math.max(1, math.floor(w * fit)), math.max(1, math.floor(h * fit))
    x = x + math.floor((box.width - math.ceil(w / cw)) / 2)
    y = y + math.floor((box.height - math.ceil(h / ch)) / 2)
  end
  local scale = math.min(1, 640 / w, 384 / h)
  local stretch = kind == 'sixel' and sixel_scale
  return {
    x = x, y = y, cols = math.ceil(w / cw), rows = math.ceil(h / ch),
    spec = {
      kind = kind, id = id,
      display_width = stretch and w or nil, display_height = stretch and h or nil,
      width = math.max(1, math.floor(w * scale)), height = math.max(1, math.floor(h * scale)),
    },
  }
end

local function move(x, y)
  return ('\027[%d;%dH'):format(y + 1, x + 1)
end

function M.draw(area, drawing)
  api.nvim_ui_send('\0277' .. move(area.x, area.y) .. drawing .. '\0278')
end

function M.clear(area)
  if area.spec.kind == 'kitty' then
    api.nvim_ui_send(('\027_Ga=d,d=I,i=%d,q=2\027\\'):format(area.spec.id))
  else
    -- ECH uses the active background, which may still be the status line's.
    local bg = api.nvim_get_hl(0, { name = 'Normal', link = false }).bg
    local erase = { bg and ('\027[48;2;%d;%d;%dm'):format(
      math.floor(bg / 65536), math.floor(bg / 256) % 256, bg % 256) or '\027[49m' }
    for y = area.y, math.min(vim.o.lines, area.y + area.rows) - 1 do
      erase[#erase + 1] = move(area.x, y) .. ('\027[%dX'):format(area.cols)
    end
    api.nvim_ui_send('\0277' .. table.concat(erase) .. '\0278')
  end
end

return M
