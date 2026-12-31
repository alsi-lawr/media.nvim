local M = {}

local defaults = {
  close = 'q',
  pause = '<Space>',
  seek_back = { 'h', '<Left>' },
  seek_forward = { 'l', '<Right>' },
  volume_down = 'j',
  volume_up = 'k',
  loop = 'L',
  click = 'left',
  scrub = 'left',
}

function M.resolve(overrides)
  assert(type(overrides) == 'table', 'media.keys must be a table')
  local keys = vim.deepcopy(defaults)
  for action, value in pairs(overrides) do
    assert(defaults[action], 'unknown media.keys action ' .. tostring(action))
    keys[action] = value
  end
  local mouse = {}
  for _, action in ipairs({ 'click', 'scrub' }) do
    local button = keys[action]
    if button ~= false then
      assert(vim.tbl_contains({ 'left', 'middle', 'right' }, button), 'invalid media.keys.' .. action .. ' button')
      mouse[button] = mouse[button] or {}
      mouse[button][action] = true
    end
    keys[action] = nil
  end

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
  for button, events in pairs(mouse) do
    local name = button:gsub('^%l', string.upper)
    events.keys = {}
    -- Neovim translates quick successive presses into distinct mouse keys.
    for _, count in ipairs({ '', '2-', '3-', '4-' }) do
      for _, event in ipairs({ 'Mouse', 'Drag', 'Release' }) do
        local lhs = '<' .. count .. name .. event .. '>'
        assert(not bindings[vim.keycode(lhs)], 'duplicate media key ' .. lhs)
        events.keys[lhs] = event
      end
    end
  end
  return { bindings = bindings, mouse = mouse }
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

function M.apply_mouse(view, buttons, actions)
  for _, button in pairs(buttons) do
    local last, clicked
    for key, event in pairs(button.keys) do
      vim.keymap.set('n', key, function()
        local mouse = vim.fn.getmousepos()
        if event == 'Mouse' then
          last, clicked = nil, false
          local on_bar = view.timeline and view.timeline:fraction(mouse, false)
          if button.click and not on_bar and mouse.winid == view.win then
            clicked = true
            actions.pause()
          end
        end
        if clicked then
          if event == 'Release' then clicked = false end
          return ''
        end
        if not button.scrub or not view.timeline or (event ~= 'Mouse' and not last) then return key end
        local fraction = view.timeline:fraction(mouse, last ~= nil)
        if not fraction then return key end
        if fraction ~= last then actions.seek(fraction) end
        if event == 'Release' then last = nil else last = fraction end
        return ''
      end, { buffer = view.buf, expr = true, silent = true, nowait = true })
    end
  end
end

return M
