vim.opt.runtimepath:prepend(vim.fn.getcwd())
vim.env.MEDIA_NVIM_NULL_AUDIO = '1'
require('media').setup({ cells = 4096 })
vim.cmd('cd benchmarks/input')

vim.opt.termguicolors = true
vim.opt.laststatus = 3
vim.opt.statusline = '  media.nvim %= face.mp4  '
vim.opt.fillchars = { eob = ' ' }
vim.api.nvim_set_hl(0, 'StatusLine', { fg = '#cdd6f4', bg = '#313244' })
vim.api.nvim_set_hl(0, 'Normal', { fg = '#cdd6f4', bg = '#1e1e2e' })

-- Leave the command visible between plays.
local lines = {}
for i = 1, math.floor(vim.o.lines / 2) - 3 do lines[i] = '' end
local function center(text)
  return (' '):rep(math.floor((vim.o.columns - vim.fn.strdisplaywidth(text)) / 2)) .. text
end
vim.list_extend(lines, {
  center('▶  media.nvim'), '', center(':Media face.mp4'), '',
  center('Space  pause / resume     h  l  seek     q  close'),
})
vim.api.nvim_buf_set_lines(0, 0, -1, false, lines)
vim.cmd('match Title /▶  media.nvim/')
