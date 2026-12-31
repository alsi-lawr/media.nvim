local playback = require('media.playback')
local M = { close = playback.close }
local root = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':p:h:h')
local defaults = { helper = root .. '/target/release/media-nvim', workers = 1, fps = 30, cells = 1920, hwdec = false }
local maxima = { workers = 4, fps = 30, cells = 4096 }
local config = defaults

function M.setup(options)
  assert(type(options) == 'table', 'media.setup expects a table')
  local next_config = vim.deepcopy(defaults)
  for name, value in pairs(options) do
    if name == 'hwdec' then
      assert(type(value) == 'boolean', 'media.hwdec must be a boolean')
      next_config.hwdec = value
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
end

function M.open(path)
  return playback.open(path, config)
end

return M
