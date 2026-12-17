--[[
A figure's caption, styled as a caption.

A caption written as an ordinary paragraph is set in the body font, and on the page there is
nothing to tell a reader where the caption ends and the argument resumes. The journal's own
typesetting will do this; the author reading a draft, and the co-author reading the .docx,
get it here.

The caption of a figure is the paragraph that follows it: a paragraph whose text begins
"Figure 1.", "Figure 2:", "Figure S1.", "Fig. 1.", "eFigure 1." and so on, directly after
the figure it belongs to.
That is the convention the manuscript already follows, and this filter only reads it — a
paragraph that does not follow a figure is left alone, whatever it says, and so is a figure
whose next paragraph is prose.

The number has to end at the full stop or colon, because the argument resumes under a figure
as often as a caption opens there: "Figure 1 shows the estimate ..." and "Figure 2.5-fold
higher ..." are prose, and restyling them would be the whole point of the rule lost.

The paragraph is wrapped in a div carrying `custom-style`, which pandoc's docx writer turns
into a paragraph style. The style itself is defined in the reference document the build
generates (`build/styles.py`); nothing here chooses a size.
]]

local STYLE = 'Figure Caption'

-- Whitespace, plus the two bytes U+00A0 is in UTF-8: a Lua pattern class matches bytes.
local SPACE_CLASS = '[%s\194\160]'

-- Whitespace, and the empty span a marked build puts in front of a paragraph as its
-- identifier: nothing a reader sees.
local function ignorable(inline)
  return inline.t == 'Space'
    or inline.t == 'SoftBreak'
    or (inline.t == 'Span' and #inline.content == 0)
end

-- A figure binding with alternative text expands to its image inside a span of this class,
-- so that pandoc does not print the text as a caption (`build/assemble.py`).
local FIGURE_SPAN = 'mg-figure'

local function figure_span(inline)
  return inline.t == 'Span'
    and inline.classes:includes(FIGURE_SPAN)
    and #inline.content == 1
    and inline.content[1].t == 'Image'
end

local function is_figure(block)
  -- pandoc 3 reads an image with a caption as a Figure; an image alone in a paragraph,
  -- which is what a figure binding expands to, stays a Para holding one Image, or one span
  -- holding it.
  if block.t == 'Figure' then
    return true
  end
  if block.t ~= 'Para' then
    return false
  end
  local images = 0
  for _, inline in ipairs(block.content) do
    if inline.t == 'Image' or figure_span(inline) then
      images = images + 1
    elseif not ignorable(inline) then
      return false
    end
  end
  return images == 1
end

-- The words a caption's number follows, as Lua patterns: "Figure 1.", "Fig. 1." and a
-- supplement's "eFigure 1.". G2 holds each as the figure's caption, and the build set only
-- the first in the caption's style.
local LABELS = { 'Figure', 'Fig%.', 'eFigure' }

local function is_caption(block)
  if block.t ~= 'Para' then
    return false
  end
  -- The trailing space lets one pattern cover a caption that is only "Figure 1." as well as
  -- one that goes on, and the %s after the stop is what keeps "Figure 2.5-fold" out.
  local text = pandoc.utils.stringify(block) .. ' '
  -- SPACE_CLASS, not %s: Lua patterns know nothing of U+00A0, and a caption pasted from Word
  -- or typeset by pandoc after an abbreviation has a no-break space where a space was typed.
  for _, word in ipairs(LABELS) do
    if text:match('^' .. word .. SPACE_CLASS .. '+S?%d+[%.:]' .. SPACE_CLASS) then
      return true
    end
  end
  return false
end

-- Where `code_links` is on, a figure's image carries the address of the script that drew it
-- (`build/code_links.py`). It is taken off the image, which Word has no use for, and placed
-- after the figure's caption, or directly after the figure where no caption follows, as a
-- paragraph of its own holding one link, in a style of its own that `import` leaves out.
local CODE_ATTRIBUTE = 'mg-code'
local CODE_STYLE = 'Code Link'
local CODE_WORDS = 'Code'

local function code_address(block)
  local address = nil
  block = block:walk({
    Image = function(image)
      local found = image.attributes[CODE_ATTRIBUTE]
      if found then
        address = found
        image.attributes[CODE_ATTRIBUTE] = nil
        return image
      end
    end,
  })
  return block, address
end

local function code_paragraph(address)
  local link = pandoc.Link({ pandoc.Str(CODE_WORDS) }, address)
  return pandoc.Div({ pandoc.Para({ link }) },
    pandoc.Attr('', {}, { { 'custom-style', CODE_STYLE } }))
end

function Blocks(blocks)
  local out = pandoc.List()
  local after_figure = false
  local pending = nil
  for _, block in ipairs(blocks) do
    if after_figure and is_caption(block) then
      out:insert(pandoc.Div({ block }, pandoc.Attr('', {}, { { 'custom-style', STYLE } })))
      if pending then
        out:insert(code_paragraph(pending))
        pending = nil
      end
      after_figure = false
    else
      if pending then
        out:insert(code_paragraph(pending))
        pending = nil
      end
      local figure = is_figure(block)
      if figure then
        block, pending = code_address(block)
      end
      out:insert(block)
      after_figure = figure
    end
  end
  if pending then
    out:insert(code_paragraph(pending))
  end
  return out
end
