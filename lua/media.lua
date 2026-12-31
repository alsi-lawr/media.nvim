local playback = require('media.playback')
local auto = require('media.auto')
local keys = require('media.keys')
local M = {}
local root = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':p:h:h')
local defaults = {
  renderer = 'auto',
  keys = keys.resolve({}),
  helper = root .. '/target/release/media-nvim', workers = 1, fps = 30, cells = 65536, hwdec = false, auto = false,
}
local maxima = { workers = 4, fps = 30, cells = 65536 }
local config = vim.deepcopy(defaults)
local renderers = { 'auto', 'kitty', 'sixel', 'cell' }

local function renderer(name)
  assert(vim.tbl_contains(renderers, name), 'media.renderer must be auto, kitty, sixel or cell')
  return name
end

function M.renderer(name)
  config.renderer = renderer(name)
  playback.renderer(name)
end

function M.setup(options)
  assert(type(options) == 'table', 'media.setup expects a table')
  local next_config = vim.deepcopy(defaults)
  for name, value in pairs(options) do
    if name == 'hwdec' or name == 'auto' then
      assert(type(value) == 'boolean', 'media.' .. name .. ' must be a boolean')
      next_config[name] = value
    elseif name == 'keys' then
      next_config.keys = keys.resolve(value)
    elseif name == 'renderer' then
      next_config.renderer = renderer(value)
    elseif name == 'helper' then
      assert(type(value) == 'string' and value ~= '', 'media.helper must be a path')
      next_config.helper = value
    else
      assert(maxima[name], 'unknown media option ' .. tostring(name))
      assert(type(value) == 'number' and value > 0 and value % 1 == 0,
        'media.' .. name .. ' must be a positive integer')
      next_config[name] = math.min(value, maxima[name])
    end
  end
  config = next_config
  auto.setup(config)
end

function M.close()
  auto.cancel()
  playback.close()
end

function M.open(path)
  auto.cancel()
  return playback.open(path, config)
end

return M
