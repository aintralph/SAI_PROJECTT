import re
from itertools import groupby
from operator import itemgetter

from django.utils.html import format_html, format_html_join


BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
LIST_ITEM = re.compile(r"(?:(?P<number>[0-9]+)[.)]|[-*+])[ \t]+(?P<text>\S.*)")
HEADING = re.compile(r"#{1,6}[ \t]+(.+)")
FLATTENED_ITEM = re.compile(r"(?:(?<!\S)|(?<=[.:!?*]))([0-9]+[.)])[ \t]*(?=\*\*)")
FLATTENED_LABEL = re.compile(r"(?:(?<=[.!?])|(?<=\*\*))[ \t]*(?=\*\*[^*\n]+:[^*\n]*\*\*)")
FLATTENED_TITLE = re.compile(r"^(\*\*[^*\n]+\*\*)[ \t]*(?=\S)")


def _split_legacy_criteria(criteria):
    # The old single-line input could flatten a pasted rubric's list and headings.
    if "\n" in criteria or "\r" in criteria or not FLATTENED_ITEM.search(criteria):
        return criteria
    criteria = FLATTENED_ITEM.sub(r"\n\1 ", criteria)
    criteria = FLATTENED_LABEL.sub("\n", criteria)
    return FLATTENED_TITLE.sub(r"\1\n\n", criteria)


def _criteria_line(line):
    line = line.strip()
    if not line:
        return "blank", "", None
    item = LIST_ITEM.fullmatch(line)
    if item:
        number = item["number"]
        return "ordered" if number else "unordered", item["text"], number
    heading = HEADING.fullmatch(line)
    if heading:
        return "heading", heading[1], None
    return "paragraph", line, None


def _inline_format(text):
    return format_html_join(
        "", "{}",
        ((format_html("<strong>{}</strong>", part) if index % 2 else part,)
         for index, part in enumerate(BOLD.split(text))),
    )


def render_comparison_criteria(criteria):
    """Render rubric text with lists and emphasis while escaping pasted markup."""
    lines = map(_criteria_line, _split_legacy_criteria(criteria).splitlines())
    blocks = []
    for kind, group in groupby(lines, key=itemgetter(0)):
        rows = list(group)
        if kind == "ordered":
            items = format_html_join(
                "", '<li value="{}">{}</li>', ((number, _inline_format(text)) for _, text, number in rows)
            )
            blocks.append(format_html("<ol>{}</ol>", items))
        elif kind == "unordered":
            items = format_html_join("", "<li>{}</li>", ((_inline_format(text),) for _, text, _ in rows))
            blocks.append(format_html("<ul>{}</ul>", items))
        elif kind == "heading":
            blocks.append(format_html_join("", "<h4>{}</h4>", ((_inline_format(text),) for _, text, _ in rows)))
        elif kind == "paragraph":
            paragraph = "\n".join(text for _, text, _ in rows)
            blocks.append(format_html("<p>{}</p>", _inline_format(paragraph)))
    return format_html_join("\n", "{}", ((block,) for block in blocks))
