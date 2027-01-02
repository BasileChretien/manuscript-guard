"""Whether a page's words say the value a model gives a rule on a box, the graphical abstract or the
figures' files (`journal_block_words`). The sentences are in the ways journals write theirs, and are
nobody's own."""

from __future__ import annotations

import re

import pytest

from manuscript_guard.journal_block_words import _CHOICES, _KINDS, _NUMBERS, says
from manuscript_guard.journal_blocks import KEYS, by_fields
from manuscript_guard.text.measures import measures

#: What is looked for in the words another way than as a number or as one of a few.
OTHERWISE = {"required", "formats", "alt_text", "aspect_ratio", "headings"}


@pytest.mark.parametrize(
    ("rule", "value", "words", "before"),
    [
        (
            "boxes.highlights",
            {"items_min": 3, "items_max": 5, "item_max_chars": 85},
            "Include 3 to 5 highlights, each of at most 85 characters with the spaces.",
            "",
        ),
        (
            "boxes.highlights",
            {"items_min": 3, "items_max": 5},
            "Give three to five bullet points.",
            "Highlights\nThey are printed with the paper. ",
        ),
        ("boxes.highlights", {"required": True}, "Highlights are mandatory for this journal.", ""),
        ("boxes.highlights", {"required": False}, "Highlights are optional.", ""),
        ("boxes.highlights", {"required": False}, "Highlights are not mandatory.", ""),
        (
            "boxes.highlights",
            {"file": "separate"},
            "Submit the highlights in a separate editable file.",
            "",
        ),
        (
            "boxes.key-points",
            {"max_words": 100},
            "Key Points (75-100 words) under Question and Meaning",
            "",
        ),
        (
            "boxes.key-points",
            {"headings": ["Question", "Meaning"]},
            "Key Points (75-100 words) under Question and Meaning",
            "",
        ),
        (
            "boxes.key-points",
            {"item_max_words": 20, "items_max": 5},
            "up to five key points, each no longer than 20 words",
            "",
        ),
        (
            "graphical_abstract.min_width_px",
            1328,
            "a graphical abstract of a minimum of 1328 x 531 pixels (w x h)",
            "",
        ),
        (
            "graphical_abstract.min_height_px",
            531,
            "a graphical abstract of a minimum of 1328 x 531 pixels (w x h)",
            "",
        ),
        (
            "graphical_abstract.width_px",
            1200,
            "Draw it 1,200 pixels wide and 675 pixels high.",
            "The graphical abstract\n",
        ),
        (
            "graphical_abstract.required",
            True,
            "A graphical abstract is required for all articles",
            "",
        ),
        (
            "graphical_abstract.required",
            False,
            "Graphical abstracts are encouraged but not required",
            "",
        ),
        (
            "graphical_abstract.formats",
            ["png", "tiff"],
            "Save the graphical abstract in PNG or TIFF",
            "",
        ),
        ("figures.formats", ["eps", "tiff"], "Send each figure as an EPS or TIFF file", ""),
        (
            "figures.min_dpi",
            {"halftone": 300, "combination": 500, "line_art": 1000},
            "300 DPI for halftone images; 500 DPI for combination art; 1000 DPI for line art",
            "",
        ),
        (
            "figures.min_dpi",
            {"halftone": 300, "combination": 600, "line_art": 1200},
            "Photographs need 300 dpi, mixed art 600 and line art 1,200.",
            "",
        ),
        (
            "figures.min_dpi",
            {"halftone": 300, "line_art": 300},
            "All figures are of 300 dpi or greater",
            "",
        ),
        ("figures.max_dpi", 600, "No figure is of more than 600 dpi", ""),
        ("figures.widths_mm", [85, 175], "A figure is 8.5 cm or 17.5 cm wide", ""),
        ("figures.widths_mm", [89, 178], "Figures are 3.5 or 7 inches wide", ""),
        ("figures.max_height_mm", 230, "A figure is 170 mm wide and 230 mm high at most", ""),
        ("figures.max_file_mb", 10, "Each figure file is of 10 MB or less", ""),
        (
            "figures.min_text_pt",
            7,
            "Letters of 7 points or more, and lines of 0.5 points or more",
            "",
        ),
        (
            "figures.min_line_pt",
            0.5,
            "Letters of 7 points or more, and lines of 0.5 points or more",
            "",
        ),
        ("figures.min_line_pt", 0.3, "do not use line weights less than 0.3 pt", ""),
        ("figures.min_text_pt", 8, "Use 8-12 point lettering", ""),
        ("figures.legend_words", 300, "A legend has up to 300 words.", ""),
        ("figures.alt_text", "required", "Alternative text is required for every figure", ""),
        ("figures.alt_text", "requested", "We encourage alt text for figures", ""),
        (
            "figures.alt_text_max_chars",
            150,
            "Give alt text for each figure, in 150 characters at most",
            "",
        ),
        ("figures.print", "greyscale", "Figures are printed in black and white", ""),
        (
            "figures.applies_from",
            "acceptance",
            "These figure rules apply once a paper is accepted",
            "",
        ),
        (
            "boxes.highlights",
            {"required": True},
            "Authors must provide three to five highlights",
            "",
        ),
        (
            "boxes.highlights",
            {"required": True},
            "They are mandatory for every article",
            "Highlights\n",
        ),
        (
            "boxes.highlights",
            {"required": False},
            "You may submit up to five highlights with the paper",
            "",
        ),
        ("boxes.highlights", {"required": False}, "We encourage authors to write highlights", ""),
        ("boxes.highlights", {"required": True}, "Highlights (required for research papers)", ""),
        ("graphical_abstract.required", True, "Every article requires a graphical abstract", ""),
        ("graphical_abstract.required", False, "Graphical abstract (optional)", ""),
        (
            "graphical_abstract.formats",
            ["png", "tif"],
            "Save the graphical abstract in PNG or TIFF",
            "",
        ),
        ("figures.max_file_mb", 10, "Figure files larger than 10 MB are not accepted", ""),
        ("figures.max_file_mb", 10, "No figure file may be larger than 10 MB", ""),
        (
            "figures.min_dpi",
            {"halftone": 300, "line_art": 1000},
            "Photographs and line art are sent at 300 and 1,000 dpi respectively",
            "",
        ),
        (
            "figures.min_dpi",
            {"halftone": 300, "line_art": 300, "combination": 600},
            "Photographs and line art are sent at 300 dpi, and mixed art at 600 dpi",
            "",
        ),
        (
            "graphical_abstract.required",
            True,
            "Send us the required graphical abstract with your files",
            "",
        ),
        ("graphical_abstract.required", False, "An optional graphical abstract may be sent", ""),
        (
            "boxes.highlights",
            {"item_max_chars": 85},
            "Each has no more than 85 characters, counting spaces.",
            "Highlights\nWrite three to five bullet points. ",
        ),
        (
            "boxes.highlights",
            {"required": True},
            "Highlights are required for research articles and are optional for "
            "every other type of article.",
            "",
        ),
        (
            "boxes.key-points",
            {"max_words": 100},
            "Research articles carry a box of Key Points of 75 to 100 words, "
            "under the headings Question, Findings and Meaning.",
            "",
        ),
        (
            "graphical_abstract.required",
            False,
            "We encourage authors to submit a graphical abstract with every research article.",
            "",
        ),
        (
            "graphical_abstract.min_dpi",
            300,
            "It should be at least 1328 x 531 pixels (width x height), or larger "
            "in the same proportion, at a resolution of 300 dpi.",
            "Graphical abstract\n",
        ),
        (
            "graphical_abstract.min_width_px",
            1328,
            "It should be at least 1328 x 531 pixels (width x height), or larger "
            "in the same proportion, at a resolution of 300 dpi.",
            "Graphical abstract\n",
        ),
        (
            "graphical_abstract.max_words",
            50,
            "Do not put more than 50 words in it.",
            "Graphical abstract\n",
        ),
        (
            "graphical_abstract.max_file_mb",
            10,
            "Please send it as a TIFF, EPS or PDF file of no more than 10 MB.",
            "Graphical abstract\n",
        ),
        (
            "graphical_abstract.formats",
            ["tiff", "eps", "pdf"],
            "Please send it as a TIFF, EPS or PDF file of no more than 10 MB.",
            "Graphical abstract\n",
        ),
        (
            "figures.formats",
            ["tiff", "eps", "pdf"],
            "Figures are sent as TIFF, EPS or PDF files.",
            "",
        ),
        (
            "figures.min_dpi",
            {"halftone": 300, "combination": 500, "line_art": 1000},
            "Halftones (photographs) need at least 300 dpi, combination artwork "
            "at least 500 dpi and line art at least 1,000 dpi.",
            "",
        ),
        (
            "figures.widths_mm",
            [90, 190],
            "A figure is 90 mm wide for a single column or 190 mm wide for a "
            "double column, and no taller than 240 mm.",
            "",
        ),
        (
            "figures.max_height_mm",
            240,
            "A figure is 90 mm wide for a single column or 190 mm wide for a "
            "double column, and no taller than 240 mm.",
            "",
        ),
        (
            "figures.min_text_pt",
            7,
            "Letters in a figure are no smaller than 7 pt, and no line is thinner than 0.25 pt.",
            "",
        ),
        (
            "figures.min_line_pt",
            0.25,
            "Letters in a figure are no smaller than 7 pt, and no line is thinner than 0.25 pt.",
            "",
        ),
        ("figures.legend_words", 300, "Each legend has at most 300 words.", "Figures\n"),
        ("figures.alt_text", "required", "Alternative text is required for every figure.", ""),
        (
            "figures.alt_text_max_chars",
            150,
            "Alternative text is required for every figure. Keep it under 150 characters.",
            "",
        ),
        (
            "figures.applies_from",
            "acceptance",
            "These rules for artwork apply once the paper has been accepted.",
            "",
        ),
        (
            "boxes.research-in-context",
            {"headings": ["Evidence before this study", "Added value of this study"]},
            "Research in context has the parts Evidence before this study and "
            "Added value of this study",
            "",
        ),
        (
            "boxes.plain-language-summary",
            {"max_words": 200},
            "A plain language summary of up to 200 words",
            "",
        ),
        ("figures.print", "greyscale", "Figures are printed in greyscale", ""),
        ("figures.max_file_mb", 10, "Keep figure files below 10MB each", ""),
        (
            "figures.min_dpi",
            {"halftone": 300, "combination": 300, "line_art": 300},
            "All figures need a resolution of at least 300 dpi",
            "",
        ),
        (
            "figures.widths_mm",
            [85, 175],
            "Column widths are 85 mm (single) and 175 mm (double)",
            "Figures\n",
        ),
        (
            "boxes.highlights",
            {"items_min": 3, "items_max": 5},
            "Highlights (3-5 bullet points)",
            "",
        ),
        (
            "boxes.highlights",
            {"item_max_chars": 85},
            "maximum 85 characters per bullet point including spaces",
            "Highlights\n",
        ),
        ("graphical_abstract.aspect_ratio", "16:9", "The visual abstract has a ratio of 16:9", ""),
        ("boxes.key-points", {"items_max": 3}, "3 key points of one sentence each", ""),
        (
            "boxes.highlights",
            {"required": True},
            "Authors must supply highlights with their revised manuscript.",
            "",
        ),
        (
            "boxes.highlights",
            {"items_max": 4, "item_max_words": 20},
            "Up to four highlights may be given, each of no more than 20 words.",
            "",
        ),
        (
            "boxes.key-points",
            {"required": True},
            "Key messages: mandatory for original research.",
            "",
        ),
        (
            "boxes.plain-language-summary",
            {"required": False, "max_words": 150},
            "You are welcome to add a lay summary of at most 150 words.",
            "",
        ),
        ("graphical_abstract.required", True, "A graphical abstract is required at revision.", ""),
        ("graphical_abstract.required", False, "A visual abstract is optional.", ""),
        (
            "graphical_abstract.aspect_ratio",
            "16:9",
            "Use a 16:9 aspect ratio for the visual abstract.",
            "",
        ),
        (
            "graphical_abstract.min_text_pt",
            12,
            "Text in the graphical abstract should be at least 12 points.",
            "",
        ),
        (
            "graphical_abstract.width_px",
            1200,
            "Graphical abstracts are 1200 pixels wide and 675 pixels high.",
            "",
        ),
        (
            "graphical_abstract.height_px",
            675,
            "Graphical abstracts are 1200 pixels wide and 675 pixels high.",
            "",
        ),
        ("figures.formats", ["png", "jpeg"], "We accept figures in PNG and JPG format.", ""),
        ("figures.max_file_mb", 20, "Each figure file must not exceed 20 MB.", ""),
        (
            "figures.widths_mm",
            [80, 170],
            "Illustrations are reproduced at 8 cm (one column) or 17 cm (two columns) in width.",
            "",
        ),
        (
            "figures.min_dpi",
            {"halftone": 300, "line_art": 600},
            "Resolution: 300 dpi (halftones) and 600 dpi (line drawings).",
            "Figures\n",
        ),
        ("figures.print", "colour", "All figures are printed in colour at no charge.", ""),
        ("figures.min_line_pt", 0.5, "Use lines of 0.5 pt or thicker in graphs.", ""),
        (
            "figures.alt_text",
            "requested",
            "Authors are encouraged to provide alt text for their figures.",
            "",
        ),
        (
            "figures.alt_text_max_chars",
            125,
            "Alt text should have a maximum of 125 characters for each figure.",
            "",
        ),
        ("figures.legend_words", 100, "Figure captions are limited to 100 words.", ""),
        ("figures.print", "colour", "Figures are printed in colour at no extra charge.", ""),
        (
            "boxes.key-points",
            {"item_max_words": 25},
            "A Key Messages box: three statements, of no more than 25 words a sentence.",
            "",
        ),
        (
            "boxes.key-points",
            {"item_max_words": 25},
            "A Key Messages box: three statements of one sentence each, of no more than 25 words "
            "a sentence.",
            "",
        ),
        (
            "figures.max_file_mb",
            15,
            "Keep each file under 15 MB, and the whole submission under 60 MB.",
            "Figures\n",
        ),
        (
            "figures.widths_mm",
            [88, 180],
            "One-column figures measure 88 mm, two-column figures 180 mm",
            "",
        ),
        ("figures.max_height_mm", 240, "A figure is 90 mm wide, and no taller than 240 mm.", ""),
        (
            "boxes.plain-language-summary",
            {"max_words": 200},
            "A plain language summary of the article has up to 200 words.",
            "",
        ),
    ],
)
def test_the_words_say_the_value(rule, value, words, before) -> None:
    assert says(rule, value, words, before)


@pytest.mark.parametrize(
    ("rule", "value", "words", "before"),
    [
        (
            "boxes.highlights",
            {"items_min": 5},
            "Include 3 to 5 highlights, each of at most 85 characters.",
            "",
        ),
        (
            "boxes.highlights",
            {"items_max": 3},
            "Include 3 to 5 highlights, each of at most 85 characters.",
            "",
        ),
        (
            "boxes.highlights",
            {"items_max": 85},
            "Include 3 to 5 highlights, each of at most 85 characters.",
            "",
        ),
        (
            "boxes.highlights",
            {"item_max_words": 85},
            "Include 3 to 5 highlights, each of at most 85 characters.",
            "",
        ),
        (
            "boxes.highlights",
            {"items_min": 3, "items_max": 5},
            "Give three to five bullet points.",
            "Key points\nThey are printed with the paper. ",
        ),
        (
            "boxes.highlights",
            {"items_min": 3, "items_max": 5},
            "Give three to five bullet points.",
            "",
        ),
        ("boxes.highlights", {"required": True}, "Highlights are optional.", ""),
        ("boxes.highlights", {"required": True}, "Highlights are not mandatory.", ""),
        (
            "boxes.highlights",
            {"required": True},
            "Each highlight must be at most 85 characters.",
            "",
        ),
        (
            "boxes.highlights",
            {"file": "manuscript"},
            "Submit the highlights in a separate editable file.",
            "",
        ),
        (
            "boxes.key-points",
            {"max_words": 75},
            "Key Points (75-100 words) under Question and Meaning",
            "",
        ),
        (
            "boxes.key-points",
            {"headings": ["Findings"]},
            "Key Points (75-100 words) under Question and Meaning",
            "",
        ),
        (
            "boxes.key-points",
            {"max_words": 20},
            "up to five key points, each no longer than 20 words",
            "",
        ),
        (
            "graphical_abstract.min_height_px",
            1328,
            "a graphical abstract of a minimum of 1328 x 531 pixels (w x h)",
            "",
        ),
        (
            "graphical_abstract.width_px",
            1328,
            "a graphical abstract of a minimum of 1328 x 531 pixels (w x h)",
            "",
        ),
        (
            "graphical_abstract.min_width_px",
            1200,
            "Draw it 1,200 pixels wide and 675 pixels high.",
            "The graphical abstract\n",
        ),
        (
            "graphical_abstract.required",
            True,
            "Graphical abstracts are encouraged but not required",
            "",
        ),
        (
            "graphical_abstract.formats",
            ["pdf"],
            "Save the graphical abstract in PNG or TIFF, not PDF",
            "",
        ),
        (
            "graphical_abstract.max_words",
            40,
            "Each figure has up to 40 words.",
            "The graphical abstract\nIt is one image. \nFigures\n",
        ),
        ("figures.formats", ["tiff"], "Save the graphical abstract in PNG or TIFF", ""),
        ("figures.formats", ["jpg"], "Send each figure as TIFF; JPEG files are not accepted", ""),
        (
            "figures.min_dpi",
            {"halftone": 500},
            "300 DPI for halftone images; 500 DPI for combination art",
            "Figures\n",
        ),
        (
            "figures.min_dpi",
            {"halftone": 600},
            "Photographs need 300 dpi, mixed art 600 and line art 1,200.",
            "",
        ),
        ("figures.min_dpi", {"halftone": 600}, "No figure is of more than 600 dpi", ""),
        ("figures.max_dpi", 300, "All figures are of 300 dpi or greater", ""),
        ("figures.max_dpi", 300, "All figures are of 300 dpi", ""),
        ("figures.widths_mm", [230], "A figure is 170 mm wide and 230 mm high at most", ""),
        ("figures.max_height_mm", 170, "A figure is 170 mm wide and 230 mm high at most", ""),
        (
            "figures.min_line_pt",
            7,
            "Letters of 7 points or more, and lines of 0.5 points or more",
            "",
        ),
        ("figures.min_text_pt", 12, "Use 8-12 point lettering", ""),
        ("figures.legend_words", 300, "The abstract has up to 300 words.", ""),
        ("figures.alt_text", "requested", "Alternative text is required for every figure", ""),
        ("figures.print", "colour", "Figures are printed in black and white", ""),
        ("boxes.highlights", {"required": True}, "We encourage authors to write highlights", ""),
        (
            "graphical_abstract.required",
            True,
            "The graphical abstract must have a white background",
            "",
        ),
        (
            "graphical_abstract.required",
            True,
            "A white background is required for the graphical abstract",
            "",
        ),
        ("graphical_abstract.formats", ["png"], "Save the graphical abstract in PNG or TIFF", ""),
        ("boxes.highlights", {"items_max": 5}, "This highlights the need for five sentences", ""),
        (
            "figures.min_dpi",
            {"line_art": 300},
            "Photographs and line art are sent at 300 and 1,000 dpi respectively",
            "",
        ),
        (
            "figures.min_dpi",
            {"combination": 300},
            "Photographs and line art are sent at 300 dpi, and mixed art at 600 dpi",
            "",
        ),
        (
            "figures.print",
            "colour",
            "Figures are printed in colour for a charge, or else in black and white",
            "",
        ),
        (
            "figures.applies_from",
            "submission",
            "At submission figures may be in the text; once accepted, send each as a file",
            "",
        ),
        (
            "boxes.highlights",
            {"file": "separate"},
            "Put the highlights in the manuscript or in a separate file",
            "",
        ),
        ("graphical_abstract.required", False, "Text is optional in the graphical abstract", ""),
        (
            "graphical_abstract.required",
            False,
            "It is not mandatory to send a cover image",
            "Graphical abstract\n",
        ),
        ("figures.formats", ["tiff"], "Supplementary figures are sent as TIFF", ""),
        (
            "figures.min_dpi",
            {"halftone": 150, "combination": 150, "line_art": 150},
            "Supplementary figures may be sent in any format, at 150 dpi.",
            "",
        ),
        (
            "figures.formats",
            ["tiff", "eps", "pdf", "png"],
            "Figures are sent as TIFF, EPS or PDF files.",
            "",
        ),
        (
            "graphical_abstract.width_px",
            1328,
            "It should be at least 1328 x 531 pixels (width x height), or larger "
            "in the same proportion",
            "Graphical abstract\n",
        ),
        (
            "boxes.highlights",
            {"items_max": 85},
            "Each has no more than 85 characters, counting spaces.",
            "Highlights\n",
        ),
        (
            "boxes.highlights",
            {"max_words": 250},
            "The highlights stand after an abstract of no more than 250 words",
            "",
        ),
        (
            "boxes.key-points",
            {"max_words": 250},
            "Key points follow the abstract, which has up to 250 words",
            "",
        ),
        (
            "figures.legend_words",
            4000,
            "The main text holds at most 4,000 words without the legends",
            "",
        ),
        (
            "graphical_abstract.max_words",
            250,
            "The graphical abstract stands beside the abstract of 250 words",
            "",
        ),
        ("figures.max_dpi", 300, "Figures of 300 dpi are enough", ""),
        ("figures.min_text_pt", 12, "Type the figure legends in 12 point text", ""),
        (
            "figures.alt_text_max_chars",
            150,
            "Titles have up to 150 characters, and figures have alternative text",
            "",
        ),
        (
            "figures.max_height_mm",
            240,
            "The printed page is 240 mm high and holds up to four figures",
            "",
        ),
        ("graphical_abstract.min_dpi", 600, "Figures: 600 dpi", "Graphical abstract\n"),
        ("boxes.highlights", {"required": True}, "Highlights are required only on request", ""),
        (
            "boxes.highlights",
            {"required": True},
            "Research articles require highlights only if the editor asks",
            "",
        ),
        ("figures.print", "colour", "Colour figures are printed in black and white", ""),
        (
            "boxes.key-points",
            {"headings": ["Findings"]},
            "Key points do not need the heading Findings",
            "",
        ),
        (
            "boxes.highlights",
            {"items_max": 20},
            "Up to four highlights may be given, each of no more than 20 words.",
            "",
        ),
        (
            "boxes.highlights",
            {"max_words": 20},
            "Up to four highlights may be given, each of no more than 20 words.",
            "",
        ),
        ("boxes.highlights", {"required": True}, "You are welcome to add highlights.", ""),
        ("boxes.highlights", {"required": False}, "Highlights are required.", ""),
        ("graphical_abstract.required", True, "Graphical abstracts are not required.", ""),
        (
            "graphical_abstract.width_px",
            675,
            "Graphical abstracts are 1200 pixels wide and 675 pixels high.",
            "",
        ),
        ("graphical_abstract.max_words", 300, "Figures need 300 dpi", "Graphical abstract\n"),
        (
            "graphical_abstract.min_text_pt",
            300,
            "Text in the graphical abstract needs 300 dpi.",
            "",
        ),
        ("figures.formats", ["png"], "We accept figures in PNG and JPG format.", ""),
        ("figures.formats", ["gif", "tiff"], "Figures are TIFF files; GIF files are refused.", ""),
        (
            "figures.min_dpi",
            {"halftone": 600, "line_art": 300},
            "Resolution: 300 dpi (halftones) and 600 dpi (line drawings).",
            "Figures\n",
        ),
        ("figures.print", "colour", "Figures are in colour online and in greyscale in print.", ""),
        ("figures.print", "colour", "There is a charge to print figures in colour.", ""),
        ("figures.alt_text", "required", "Alt text for figures is encouraged.", ""),
        (
            "figures.max_file_mb",
            50,
            "The submission with its figures must not exceed 50 MB in total.",
            "",
        ),
        ("figures.legend_words", 100, "Figure titles are limited to 100 words.", ""),
        (
            "figures.applies_from",
            "acceptance",
            "Figures may be changed after acceptance at the author's cost.",
            "",
        ),
        (
            "figures.applies_from",
            "submission",
            "Low-resolution figures are fine at submission.",
            "",
        ),
        (
            "figures.max_height_mm",
            170,
            "Illustrations are reproduced at 8 cm (one column) or 17 cm (two columns) in width.",
            "",
        ),
        ("figures.min_text_pt", 0.5, "Use lines of 0.5 pt or thicker in graphs.", ""),
        ("figures.print", "colour", "There is an extra charge to print figures in colour.", ""),
        (
            "boxes.key-points",
            {"max_words": 25},
            "A Key Messages box: three statements, of no more than 25 words a sentence.",
            "",
        ),
        (
            "figures.alt_text",
            "requested",
            "This is recommended.",
            "Figures\nEach may have 6 panels. ",
        ),
        (
            "figures.legend_words",
            50,
            "A caption of up to 50 words goes with it.",
            "Graphical abstract\nSupply one image. ",
        ),
        (
            "graphical_abstract.max_words",
            50,
            "A caption of up to 50 words goes with it.",
            "Graphical abstract\nSupply one image. ",
        ),
        (
            "boxes.highlights",
            {"max_words": 5000},
            "Papers have up to 5,000 words.",
            "Highlights are optional. ",
        ),
        ("boxes.highlights", {"required": False}, "Highlights are not needed for letters.", ""),
        (
            "figures.widths_mm",
            [2],
            "One-column figures measure 88 mm, two-column figures 180 mm",
            "",
        ),
        (
            "graphical_abstract.max_words",
            4,
            "Four or five words per label of the graphical abstract are enough",
            "",
        ),
        (
            "figures.max_file_mb",
            60,
            "Keep each file under 15 MB, and the whole submission under 60 MB.",
            "Figures\n",
        ),
    ],
)
def test_the_words_do_not_say_the_value(rule, value, words, before) -> None:
    assert not says(rule, value, words, before)


def test_every_rule_of_the_blocks_is_looked_for_in_the_words() -> None:
    """A rule that is added and read nowhere here would be taken with whatever a model says."""
    names = {key.partition(".")[2] for block in KEYS.values() for key in block
             if not by_fields(key)}  # fmt: skip
    boxes = {"required", "items_min", "items_max", "item_max_chars", "item_max_words", "max_words",
             "file", "headings"}  # fmt: skip
    assert names | boxes == {*_NUMBERS, *_CHOICES, *OTHERWISE}


@pytest.mark.parametrize(
    ("rule", "value", "words"),
    [
        ("figures.alt_text", "required", "Give alternative text for each figure."),
        ("figures.alt_text_max_chars", 150, "Keep it under 150 characters."),
        ("graphical_abstract.min_height_px", 600,
         "The graphical abstract has a minimum width of 1,200 pixels, height 600 pixels."),
        ("figures.widths_mm", [85, 170], "Figures: single column 85, double column 170"),
        ("boxes.highlights", {"items_max": 5}, "Les points forts sont au plus cinq."),
    ],
)  # fmt: skip
def test_a_block_s_value_said_in_other_words_is_not_proposed(rule, value, words) -> None:
    """Nothing is lost: the rule is open, and the person gives it from the page (Known gaps)."""
    assert not says(rule, value, words)


def test_words_after_another_block_is_pointed_at_are_taken_as_its() -> None:
    """They name no block themselves, and the last one the page names is taken for theirs (Known
    gaps). The person reads the lines around them before they say yes."""
    before = "Each figure is a file of its own, unlike the graphical abstract. "
    words = "Send a file of at most 10 MB."
    assert says("graphical_abstract.max_file_mb", 10, words, before)
    assert not says("figures.max_file_mb", 10, words, before)


def test_characters_with_no_each_are_an_items() -> None:
    """Known gaps: a page says it both ways, and the person sees the sentence."""
    for most in (85, 400):
        words = f"Highlights have up to {most} characters."
        assert says("boxes.highlights", {"item_max_chars": most}, words, "")


# ------------------------------------------------------------------------------- a whole page

#: What the review of this reading found, each with whether the words say it.
REVIEWED = [
    (
        "boxes.highlights",
        {"max_words": 250},
        "No more than 250 words.",
        "Highlights\nThree to five bullet points.\nAbstract\n",
        False,
    ),
    (
        "boxes.highlights",
        {"max_words": 250},
        "No more than 250 words.",
        "Highlights\nThree to five bullet points.\nSummary\n",
        False,
    ),
    (
        "boxes.highlights",
        {"max_words": 250},
        "The abstract’s limit is 250 words.",
        "Highlights\nThree to five bullet points.\n",
        False,
    ),
    (
        "boxes.highlights",
        {"item_max_chars": 85},
        "Maximum 85 characters per bullet point.",
        "Highlights\nThree to five bullet points.\n",
        True,
    ),
    (
        "boxes.highlights",
        {"items_min": 3, "items_max": 5},
        "Give three to five bullet points.",
        "Highlights\nThey stand after the abstract.\n",
        True,
    ),
    (
        "boxes.highlights",
        {"items_min": 3, "items_max": 5},
        "Give three to five bullet points.",
        "Abstract\nUp to 250 words.\nHighlights\n",
        True,
    ),
    (
        "graphical_abstract.min_width_px",
        1200,
        "It is at least 1,200 pixels wide.",
        "Graphical abstract\nA graphical abstract is a summary of the article in one picture, "
        "beside the abstract.\n",
        True,
    ),
    (
        "boxes.key-points",
        {"max_words": 100},
        "Up to 100 words.",
        "Key points\nA box of key points stands beside the abstract.\n",
        True,
    ),
    (
        "boxes.highlights",
        {"items_max": 2},
        "Each highlight should be no more than two sentences.",
        "",
        False,
    ),
    (
        "boxes.highlights",
        {"items_max": 1},
        "Highlights: each bullet is at most one sentence.",
        "",
        False,
    ),
    (
        "boxes.highlights",
        {"items_max": 5},
        "Highlights are five bullet points of one sentence each.",
        "",
        True,
    ),
    (
        "boxes.highlights",
        {"max_words": 20},
        "Highlights are three to five bullet points of no more than 20 words.",
        "",
        False,
    ),
    (
        "boxes.highlights",
        {"item_max_words": 20},
        "Highlights are three to five bullet points of no more than 20 words.",
        "",
        True,
    ),
    (
        "boxes.highlights",
        {"item_max_words": 20},
        "Highlights are three to five bullet points of no more than 20 words each.",
        "",
        True,
    ),
    (
        "boxes.highlights",
        {"max_words": 100},
        "Highlights are three to five bullet points, no more than 100 words in total.",
        "",
        True,
    ),
    (
        "boxes.highlights",
        {"max_words": 100},
        "Highlights are three to five bullet points with no more than 100 words in all.",
        "",
        True,
    ),
    ("boxes.highlights", {"max_words": 100}, "Highlights have at most 100 words.", "", True),
    (
        "graphical_abstract.min_dpi",
        96,
        "The image should be readable at a size of 5 x 13 cm using a regular screen resolution "
        "of 96 dpi.",
        "Graphical abstract\n",
        False,
    ),
    (
        "graphical_abstract.min_dpi",
        300,
        "The image needs a resolution of 300 dpi.",
        "Graphical abstract\n",
        True,
    ),
    (
        "graphical_abstract.required",
        True,
        "Authors must provide alt text for the graphical abstract.",
        "",
        False,
    ),
    ("graphical_abstract.required", True, "Authors must submit a graphical abstract.", "", True),
    (
        "boxes.highlights",
        {"required": True},
        "Authors must submit three to five highlights.",
        "",
        True,
    ),
    (
        "boxes.highlights",
        {"required": True},
        "Authors must submit the abstract in the same file as the highlights.",
        "",
        False,
    ),
    ("boxes.highlights", {"required": True}, "Highlights are not required for letters.", "", False),
    (
        "boxes.highlights",
        {"required": True},
        "Highlights are not mandatory for short reports.",
        "",
        False,
    ),
    ("boxes.highlights", {"required": True}, "Highlights are never required.", "", False),
    (
        "boxes.highlights",
        {"required": True},
        "Authors no longer need to submit highlights.",
        "",
        False,
    ),
    (
        "boxes.highlights",
        {"required": True},
        "Highlights are not required for letters, but are required for research articles.",
        "",
        False,
    ),
    ("boxes.highlights", {"required": True}, "Highlights are strictly required.", "", True),
    ("boxes.highlights", {"required": True}, "Highlights are now mandatory.", "", True),
    ("figures.alt_text", "required", "Alt text is not required for decorative figures.", "", False),
    ("figures.alt_text", "required", "Alt text is required for all figures.", "", True),
    ("figures.min_dpi", {"halftone": 72}, "Figures saved at 72 dpi will be rejected.", "", False),
    ("figures.min_dpi", {"halftone": 72}, "Figures at 72 dpi are not accepted.", "", False),
    (
        "figures.min_dpi",
        {"halftone": 300},
        "Figures of less than 300 dpi are not accepted.",
        "",
        True,
    ),
    ("figures.min_dpi", {"halftone": 300}, "Figures below 300 dpi will be rejected.", "", True),
    ("figures.min_dpi", {"halftone": 300}, "Photographs need 300 dpi.", "", True),
    # A heading ends a box, whatever it names, and a line of its list does not.
    ("boxes.highlights", {"max_words": 250}, "No more than 250 words.",
     "Highlights\nThree to five bullet points.\nKeywords and funding\n", False),
    ("boxes.highlights", {"item_max_chars": 85}, "Maximum 85 characters per bullet point",
     "Highlights\nThree to five bullet points\nCore findings of the paper.\n", True),
    ("boxes.highlights", {"item_max_chars": 85}, "Maximum 85 characters per bullet point",
     "Highlights\nThree to five bullet points\n", True),
    ("figures.min_dpi", {"halftone": 300}, "At least 300 dpi.",
     "Figures\nSend each as a file.\nResolution\n", True),
    ("figures.widths_mm", [170], "At most 170 mm wide.",
     "Figures\nSend each as a file.\nTables\n", False),
]  # fmt: skip


#: Words of the same five kinds as the review's, written after its repair.
ALIKE = [
    ("boxes.highlights", {"required": True}, "Highlights aren't required.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights are not always required.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights are no longer mandatory.", "", False),
    ("boxes.highlights", {"required": True},
     "There is no requirement to submit highlights.", "", False),
    ("boxes.highlights", {"required": True},
     "It is not mandatory to submit highlights.", "", False),
    ("boxes.highlights", {"required": True}, "Authors need not submit highlights.", "", False),
    ("boxes.highlights", {"required": True},
     "Authors are not required to submit highlights.", "", False),
    ("boxes.highlights", {"required": True}, "You do not need to provide highlights.", "", False),
    ("boxes.highlights", {"required": True},
     "Highlights are neither required nor encouraged.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights were required until 2020.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights are not, as a rule, required.", "", False),
    ("boxes.highlights", {"required": True}, "No highlights are required.", "", False),
    ("boxes.highlights", {"required": True}, "Short reports do not require highlights.", "", False),
    ("boxes.highlights", {"required": True}, "The journal does not require highlights.", "", False),
    ("boxes.highlights", {"required": True},
     "Highlights are required by other journals of the group, and not by this one.", "", False),
    ("boxes.highlights", {"required": True},
     "Highlights must not be included in the manuscript file.", "", False),
    ("boxes.highlights", {"required": True}, "Nobody has to submit highlights.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights are hardly ever required.", "", False),
    ("boxes.highlights", {"required": True}, "Authors may have to submit highlights.", "", False),
    ("boxes.highlights", {"required": True},
     "Authors must submit a paper with no highlights.", "", False),
    ("boxes.highlights", {"required": True}, "Highlights are required.", "", True),
    ("boxes.highlights", {"required": True},
     "Highlights are mandatory for this journal.", "", True),
    ("boxes.highlights", {"required": True}, "All papers must include highlights.", "", True),
    ("boxes.highlights", {"required": True}, "The journal requires highlights.", "", True),
    ("boxes.highlights", {"required": True}, "Highlights must be provided.", "", True),
    ("boxes.highlights", {"required": True},
     "Every submission must have three to five highlights.", "", True),
    ("boxes.highlights", {"required": False}, "Highlights are optional.", "", True),
    ("boxes.highlights", {"required": False}, "Highlights are not required.", "", True),
    ("boxes.highlights", {"required": False},
     "Authors are encouraged to submit highlights.", "", True),
    ("boxes.highlights", {"required": False}, "Highlights are welcome.", "", True),
    ("boxes.highlights", {"required": False}, "Highlights are not optional.", "", False),
    ("boxes.highlights", {"required": False}, "Highlights are not welcome.", "", False),
    ("boxes.highlights", {"required": False}, "Highlights are required.", "", False),
    ("boxes.highlights", {"required": False}, "Authors may not submit highlights.", "", False),
    ("graphical_abstract.required", True,
     "Provide a caption for the graphical abstract.", "", False),
    ("graphical_abstract.required", True,
     "Authors must supply the source of the graphical abstract.", "", False),
    ("graphical_abstract.required", True,
     "You must obtain permission for a graphical abstract made elsewhere.", "", False),
    ("graphical_abstract.required", True,
     "Authors must include the word count and the graphical abstract's title.", "", False),
    ("boxes.highlights", {"items_max": 1},
     "Each bullet point is one sentence.", "Highlights\n", False),
    ("boxes.highlights", {"items_max": 2},
     "Bullets have one or two sentences.", "Highlights\n", False),
    ("boxes.highlights", {"max_words": 20},
     "Bullet points must not exceed 20 words.", "Highlights\n", False),
    ("boxes.highlights", {"max_words": 20},
     "A bullet point has up to 20 words.", "Highlights\n", False),
    ("boxes.highlights", {"item_max_words": 20},
     "Bullet points must not exceed 20 words.", "Highlights\n", True),
    ("boxes.highlights", {"max_words": 100},
     "The bullet points have no more than 100 words together.", "Highlights\n", True),
    ("boxes.highlights", {"item_max_chars": 85},
     "Each highlight has up to 85 characters, including spaces.", "", True),
    ("figures.min_dpi", {"halftone": 72},
     "Images from the web are 72 dpi and print badly.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72}, "Do not send images of 72 dpi.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72}, "72 dpi will not do.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72},
     "PowerPoint exports figures at 72 dpi by default.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72},
     "Figures at 72 dpi look blurred in print.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72}, "Most screens show 72 dpi.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72},
     "Files below 300 dpi, such as 72 dpi, are returned.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 72},
     "Resolution may be reduced to 72 dpi for review.", "Figures\n", False),
    ("figures.min_dpi", {"halftone": 300}, "Figures need 300 dpi.", "Figures\n", True),
    ("figures.min_dpi", {"halftone": 300}, "Resolution: 300 dpi", "Figures\n", True),
    ("figures.min_dpi", {"halftone": 300}, "Do not send images under 300 dpi.", "Figures\n", True),
    ("figures.min_dpi", {"halftone": 300}, "Images must be 300 dpi or higher.", "Figures\n", True),
    ("figures.min_dpi", {"halftone": 300}, "Supply photographs at 300 dpi.", "Figures\n", True),
    ("figures.alt_text", "required", "Alt text is not required.", "", False),
    ("figures.alt_text", "requested", "Alt text is not required.", "", True),
]  # fmt: skip


#: The sentences of the round after that repair, and the pages they stand on.
_BOX = "4. Highlights\nThree to five bullet points.\n"
_H, _K, _G = "boxes.highlights", "boxes.key-points", "graphical_abstract.required"
AFTER_THE_REPAIR = [
    # 1. The box by another of its names, and a total said before the number.
    (_K, {"item_max_words": 100}, "Key messages should have no more than 100 words.", "", False),
    (_K, {"max_words": 100}, "Key messages should have no more than 100 words.", "", True),
    (_H, {"item_max_words": 100},
     "Include three bullet points with a total of no more than 100 words.", _BOX, False),
    (_H, {"max_words": 100},
     "Include three bullet points with a total of no more than 100 words.", _BOX, True),
    # 2. A heading with a number before it or a colon after it.
    (_H, {"item_max_chars": 50},
     "No more than 50 characters.", f"{_BOX}5. Running title\n", False),
    (_H, {"item_max_chars": 50}, "No more than 50 characters.", f"{_BOX}Running title:\n", False),
    (_H, {"item_max_chars": 85}, "No more than 85 characters each.", _BOX, True),
    # 3. Figures, under another part's heading and with no block named before.
    ("figures.widths_mm", [170], "At most 170 mm wide.", "Tables\n", False),
    ("figures.widths_mm", [170], "At most 170 mm wide.", "Figures\nSize\n", True),
    ("figures.widths_mm", [170], "At most 170 mm wide.", "", True),
    # 4. The first number of a pair is of what the second is.
    (_H, {"items_min": 1}, "Each highlight is one to two sentences.", _BOX, False),
    (_H, {"items_max": 2}, "Each highlight is 1-2 sentences.", _BOX, False),
    (_H, {"items_max": 1}, "Bullets have one or two sentences.", _BOX, False),
    (_H, {"max_words": 20}, "Each bullet has 10 to 20 words.", _BOX, False),
    (_H, {"item_max_words": 20}, "Bullets should have 10 to 20 words.", _BOX, True),
    (_H, {"items_min": 3, "items_max": 4}, "Three or four short statements.", _BOX, True),
    # 5. What goes with the graphical abstract, or is done with it.
    (_G, True, "Authors must provide alternative text to accompany the graphical abstract.", "",
     False),
    (_G, True, "You must include permission to use the graphical abstract.", "", False),
    (_H, {"required": True}, "Authors must submit three to five highlights.", "", True),
    (_G, False, "We encourage authors to submit a graphical abstract.", "", True),
]  # fmt: skip


@pytest.mark.parametrize(
    ("rule", "value", "words", "before", "said"), [*REVIEWED, *ALIKE, *AFTER_THE_REPAIR]
)
def test_the_words_say_it_or_do_not(rule, value, words, before, said) -> None:
    assert says(rule, value, words, before) is said


DECOYS = """Information for contributors
The title has at most 120 characters and the running head at most 40 characters.
The abstract has no more than 300 words. Under it come the highlights, four bullets at the most.
Each bullet is a full sentence of 15 words or fewer. Highlights are not needed for letters.
Papers have up to 5,000 words in 12 pt type with lines at 1.5 spacing and margins of 25 mm.
Tables are 170 mm wide at most.
Graphical abstract (optional)
Supply one image of 900 by 500 pixels at 200 dpi or more, as a PNG.
The image should not contain more than 25 words or 8 labels.
Four or five words per label are enough. A caption of up to 50 words goes with it.
Videos may be 100 MB and 1920 x 1080 pixels.
Research in context
It holds 450 words or fewer, and its references count towards the limit of 40.
Figures
There may be up to 8 figures, and each may have 6 panels. This is recommended.
Half-tones: 300 dpi; combinations of both: 600 dpi; anything above 1,200 dpi is reduced.
Keep each file under 15 MB, and the whole submission under 60 MB.
One-column figures measure 88 mm, two-column figures 180 mm. The height of a page is 247 mm.
The lettering is 7 pt and never below 5 pt. Axis lines are 1 point thick.
Figure titles have up to 15 words and legends up to 200 words.
In the supplement, figures may be of any size up to 50 MB.
Colour in print costs 400 euros a figure. The specifications above apply on acceptance.
Reviewing takes 30 days, with 2 reviewers.
"""
#: What the page says, each rule with its number, or with its word.
SAID = {
    ("boxes.highlights", "items_max", 4),
    ("boxes.highlights", "item_max_words", 15),
    ("graphical_abstract", "required", False),
    ("graphical_abstract", "width_px", 900),
    ("graphical_abstract", "height_px", 500),
    ("graphical_abstract", "min_dpi", 200),
    ("graphical_abstract", "max_words", 25),
    ("graphical_abstract", "max_labels", 8),
    ("boxes.research-in-context", "max_words", 450),
    ("figures.min_dpi", "halftone", 300),
    ("figures.min_dpi", "combination", 600),
    ("figures", "max_file_mb", 15),
    ("figures", "widths_mm", 88),
    ("figures", "widths_mm", 180),
    ("figures", "min_text_pt", 5),
    ("figures", "min_line_pt", 1),
    ("figures", "legend_words", 200),
    ("figures", "applies_from", "acceptance"),
}


def _each_rule() -> list[tuple[str, str]]:
    found = []
    for key in (one for block in KEYS.values() for one in block):
        block, _dot, name = key.partition(".")
        if key == "figures.min_dpi":
            found += [(key, kind) for kind in _KINDS]
        elif by_fields(key):
            found += [(key, one) for one in (*_NUMBERS, "required") if one.startswith("item")
                      or one in ("max_words", "required")]  # fmt: skip
        elif name in _NUMBERS or name in _CHOICES or name in ("required", "alt_text"):
            found.append((block, name))
    return found


def _values(name: str, numbers: list[float]) -> list[object]:
    if name == "required":
        return [True, False]
    if name == "alt_text":
        return ["required", "requested"]
    return list(_CHOICES[name]) if name in _CHOICES else list(numbers)


def test_each_number_of_a_page_goes_to_its_own_rule_and_to_no_other() -> None:
    """Every number of every sentence, asked of every rule: a model may give any of them."""
    found, asked = set(), 0
    for line in re.finditer(r"[^\n]+?(?:\.(?= |\n)|(?=\n))", DECOYS):
        numbers = sorted({one.value for one in measures(line[0])})
        asked += len(numbers)
        for rule, name in _each_rule():
            for value in _values(name, numbers):
                whole = {name: value} if "." in rule else value
                whole = [value] if name == "widths_mm" else whole
                key = rule if "." in rule else f"{rule}.{name}"
                if says(key, whole, line[0].strip(), DECOYS[: line.start()]):
                    found.add((rule, name, value))
    assert asked > 40
    assert found == SAID, (sorted(map(str, found - SAID)), sorted(map(str, SAID - found)))
