-- MEDIA_PATTERN points to the output of cargo run --release --example pattern.
-- MEDIA_RESULT points to the file where this harness records its observations.
local api = vim.api
local frames = vim.fn.readfile(vim.env.MEDIA_PATTERN)
local function log(text)
  vim.fn.writefile({ text }, vim.env.MEDIA_RESULT, 'a')
end
local function run()
  assert(#frames == 62)
  vim.o.termguicolors = true
  local buf = api.nvim_create_buf(false, true)
  api.nvim_open_win(buf, true, { relative = 'editor', width = 80, height = 24, row = 0, col = 0 })
  vim.wo.number = false
  vim.wo.relativenumber = false
  vim.wo.signcolumn = 'no'
  local channel = api.nvim_open_term(buf, {})
  local seen = {}
  local function paint(n)
    api.nvim_chan_send(channel, frames[n])
    vim.wait(20)
    vim.cmd('redraw')
    local lines = api.nvim_buf_get_lines(buf, 0, -1, false)
    assert(#lines == 24, 'scrolled to ' .. #lines)
    local w, h = 80, 24
    if n == 62 then w, h = 41, 13 end
    for i, line in ipairs(lines) do
      assert(line == (i <= h and ('▀'):rep(w) or ''), 'bad row ' .. i .. ' frame ' .. n)
    end
    for y = 1, h do
      for x = 1, w do
        seen[vim.fn.screenattr(y, x)] = true
      end
    end
  end
  paint(1)
  log('static')
  vim.wait(600)
  local start = vim.uv.hrtime()
  for i = 2, 61 do
    paint(i)
    log(('motion %d %d'):format(i - 1, vim.tbl_count(seen)))
    vim.wait(36)
  end
  assert(vim.tbl_count(seen) <= 4096, "unexpected highlight growth")
  log(('elapsed-ms %.2f'):format((vim.uv.hrtime() - start) / 1e6))
  paint(62)
  paint(62)
  log('shrink and repaint')
  vim.wait(500)
end
vim.schedule(function()
  local ok, err = pcall(run)
  log(ok and 'pass' or tostring(err))
  vim.cmd('qa!')
end)
