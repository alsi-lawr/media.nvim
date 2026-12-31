local M = {}

local defaults = {
  close = 'q',
  pause = '<Space>',
  seek_back = { 'h', '<Left>' },
  seek_forward = { 'l', '<Right>' },
  zoom_in = 'j',
  zoom_out = 'k',
  loop = 'L',
  scrub = 'left',
}

function M.resolve(overrides)
  assert(type(overrides) == 'table', 'media.keys must be a table')
  local keys = vim.deepcopy(defaults)
  for action, value in pairs(overrides) do
    assert(defaults[action], 'unknown media.keys action ' .. tostring(action))
    keys[action] = value
  end
  local button = keys.scrub
  assert(button == false or vim.tbl_contains({ 'left', 'middle', 'right' }, button),
    'invalid media.keys.scrub button')
  keys.scrub = nil

  local bindings = {}
  for action, value in pairs(keys) do
    if value ~= false then
      local list = type(value) == 'string' and { value } or value
      assert(type(list) == 'table' and vim.islist(list) and #list > 0, 'invalid media.keys.' .. action)
      for _, lhs in ipairs(list) do
        assert(type(lhs) == 'string' and lhs ~= '', 'invalid key for media.keys.' .. action)
        local code = vim.keycode(lhs)
        assert(not bindings[code], 'duplicate media key ' .. lhs)
        bindings[code] = { lhs = lhs, action = action }
      end
    end
  end
  local mouse = {}
  if button then
    local prefix = '<' .. button:gsub('^%l', string.upper)
    for _, event in ipairs({ 'Mouse', 'Drag', 'Release' }) do
      local lhs = prefix .. event .. '>'
      assert(not bindings[vim.keycode(lhs)], 'duplicate media key ' .. lhs)
      mouse[event] = lhs
    end
  end
  return { bindings = bindings, scrub = mouse }
end

function M.apply(buf, keys, actions)
  for code, binding in pairs(keys.bindings) do
    -- Keep longer viewer mappings reachable when they share a prefix.
    local nowait = true
    for other in pairs(keys.bindings) do
      if other ~= code and vim.startswith(other, code) then nowait = false end
    end
    vim.keymap.set('n', binding.lhs, actions[binding.action], { buffer = buf, silent = true, nowait = nowait })
  end
end

return M
