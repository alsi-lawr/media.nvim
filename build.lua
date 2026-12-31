local uv = vim.uv
local system = uv.os_uname()
if system.sysname ~= 'Linux' or system.machine ~= 'x86_64' then
  error('media.nvim provides prebuilt helpers for Linux x86-64 only')
end

local root = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':p:h')
local manifest = vim.json.decode(table.concat(vim.fn.readfile(root .. '/pkg.json'), '\n'))
local url = ('https://github.com/alsi-lawr/media.nvim/releases/download/v%s/media-nvim-linux-x86_64')
  :format(manifest.version)
local dir = root .. '/target/release'
vim.fn.mkdir(dir, 'p')
local fd, tmp = assert(uv.fs_mkstemp(dir .. '/media-nvim-XXXXXX'))
uv.fs_close(fd)

local ok, err = pcall(function()
  local result = vim.system({
    'curl', '-fsSL', '--proto', '=https', '--max-time', '60', '-o', tmp, url,
  }):wait()
  assert(result.code == 0, 'media.nvim download failed: ' .. result.stderr)
  assert(uv.fs_chmod(tmp, 493)) -- 0755
  assert(uv.fs_rename(tmp, dir .. '/media-nvim'))
end)
if not ok then
  uv.fs_unlink(tmp)
  error(err)
end
