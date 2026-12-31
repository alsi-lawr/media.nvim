local api = vim.api
local playback = require('media.playback')
local M = {}
local pending

local supported = {}
for ext in ('png jpg jpeg gif webp bmp apng mp4 m4v mov mkv webm avi mpg mpeg m2ts flv ogv 3gp'):gmatch('%S+') do
  supported[ext] = true
end

local function local_file(buf)
  local path = api.nvim_buf_get_name(buf)
  local ext = path:match('%.([^.]+)$')
  if not ext or not supported[ext:lower()] or path:match('^%a[%w+.-]*://') then return end
  local stat = vim.uv.fs_stat(path)
  if stat and stat.type == 'file' then return path end
end

function M.cancel()
  pending = nil
end

local function intercept(event)
  -- This buffer remains behind the viewer, even if the helper never starts.
  -- readonly alone does not block :write!.
  local buf = event.buf
  local options = vim.bo[buf]
  options.buftype = 'nofile'
  options.bufhidden = 'wipe'
  options.swapfile = false
  options.modifiable = false
  options.readonly = true
  options.buflisted = false
  vim.b[buf].media_source = true
end

function M.setup(config)
  M.cancel()
  local group = api.nvim_create_augroup('MediaAuto', {})
  if not config.auto then
    -- Release the name so :edit of the same file uses a normal buffer.
    -- The empty placeholder must stay unwritable until the user leaves it.
    for _, buf in ipairs(api.nvim_list_bufs()) do
      if vim.b[buf].media_source and vim.bo[buf].buftype == 'nofile' then
        vim.b[buf].media_source = nil
        api.nvim_buf_set_name(buf, '')
      end
    end
    return
  end

  -- BufReadCmd takes over the read even when its callback returns early.
  -- Register it only for existing local files, including startup arguments.
  local function watch(buf)
    api.nvim_clear_autocmds({ group = group, event = 'BufReadCmd', buffer = buf })
    if vim.bo[buf].buftype ~= '' and not vim.b[buf].media_source then return end
    if local_file(buf) then
      api.nvim_create_autocmd('BufReadCmd', { group = group, buffer = buf, callback = intercept })
    end
  end
  api.nvim_create_autocmd({ 'BufNew', 'BufAdd', 'BufFilePost' }, {
    group = group, callback = function(event) watch(event.buf) end,
  })
  for _, buf in ipairs(api.nvim_list_bufs()) do watch(buf) end

  api.nvim_create_autocmd('BufWinEnter', {
    group = group,
    callback = function(event)
      local buf = event.buf
      if not vim.b[buf].media_source then return end
      local path = api.nvim_buf_get_name(buf)
      local win = api.nvim_get_current_win()
      local replaces_viewer = playback.window() == win
      pending = event
      vim.schedule(function()
        if pending ~= event then return end
        M.cancel()
        if api.nvim_get_current_win() ~= win or api.nvim_get_current_buf() ~= buf then return end
        if not vim.b[buf].media_source or vim.bo[buf].modified or local_file(buf) ~= path then return end
        -- :edit from the viewer replaces its terminal in the old float.
        if replaces_viewer then api.nvim_win_close(win, false) end
        playback.open(path, config)
      end)
    end,
  })
end

return M
