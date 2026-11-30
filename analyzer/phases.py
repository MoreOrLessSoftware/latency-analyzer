"""
Where the time goes between the host present and the photon: the stream's milestones on the host present's timeline,
the segments between them, and a stacked bar of them. Shared by the run's own report and the comparison.

Everything works from a median(key) function that gives the median of a stage ('host present -> capture') or of a
summary figure ('frames_to_white'), or None, so it serves an analysed run's summary as well as a fresh analysis.
"""
import html

# The stream's milestones, in order, as stage labels from the analysis (see traces.py)
HOST_TO_CAPTURE = "host present -> capture"
CAPTURE_TO_ENCODED = "capture -> encoded"
CAPTURE_TO_HEADER = "capture -> header sent"
CAPTURE_TO_SENT = "capture -> sent"
NETWORK_HEADER = "network: header sent -> first packet"
NETWORK_LAST = "network: last sent -> last packet"
CAPTURE_TO_FIRST = "capture -> first packet"
CAPTURE_TO_LAST = "capture -> last packet"
FIRST_TO_LAST = "first packet -> last packet"
LAST_TO_HANDOVER = "last packet -> decoder hands it over"
HANDOVER_TO_GPU = "handed over -> GPU decode finished"
FIRST_TO_CLIENT_PRESENT = "first packet -> client present"
CAPTURE_TO_CLIENT_PRESENT = "capture -> client present (Moonlight's capture to present)"

# Phases of the path, for the bars: what colour each segment takes
HOST, NETWORK, CLIENT, DISPLAY, WHOLE = "host", "network", "client", "display", "whole"
PHASE_NAMES = {HOST: "Host and network: capture, encode, send", NETWORK: "Network",
               CLIENT: "Client: receive, decode, pace", DISPLAY: "Client display: present → photon",
               WHOLE: "Not broken down"}
PHASE_COLOURS = {HOST: "series", NETWORK: "series-4", CLIENT: "series-2", DISPLAY: "series-3", WHOLE: "muted"}

# The bars' colours, on top of report.STYLE's --series and --series-2. Network's yellow is checked against the other
# three for colour blindness in each theme; it takes dark labels.
STYLE = """
:root { --series-3: #1baf7a; --series-4: #d9a800; }
:root[data-theme="dark"] { --series-3: #199e70; --series-4: #c09800; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --series-3: #199e70; --series-4: #c09800; } }
svg .seg.host { fill: var(--series); }
svg .seg.network { fill: var(--series-4); }
svg .seg.client { fill: var(--series-2); }
svg .seg.display { fill: var(--series-3); }
svg .seg.whole { fill: var(--muted); }
svg .bar-label { fill: var(--text); font-size: 12px; }
svg .seg-label { fill: #fff; font-size: 11px; }
svg .seg-label.network { fill: #0b0b0b; }
svg .seg.camera { fill: var(--muted); }
svg .seg-label.camera { fill: #0b0b0b; }
svg .seg.derived { fill: url(#hatch-derived); stroke: var(--series-3); stroke-width: 1; }
svg .seg-label.derived { fill: var(--text); }
svg .hatch-bg { fill: var(--series-3); fill-opacity: 0.25; }
svg .hatch-line { stroke: var(--series-3); stroke-width: 2.5; }
svg .mark { stroke: var(--text-2); stroke-width: 1; stroke-dasharray: 3 3; }
svg .mark-label { fill: var(--text-2); font-size: 11px; }
"""

# The by-source chart's rows: what the camera measures, then each log. The camera's bar is a neutral grey, each log
# takes the colour of its side of the stream in the by-stage chart, and a span worked out from the others is hatched.
CAMERA, DERIVED = "camera", "derived"
SOURCE_NAMES = {CAMERA: "Camera: host present → photon", HOST: "Sunshine (host)", CLIENT: "Moonlight (client)"}


def milestones(m):
    """
    The run's milestones as (name, ms after the host present), in order, each from the medians of its stages. Only
    those that can be placed on the host present's timeline: everything after the capture needs Sunshine's log (for
    the capture) and Moonlight's clock sync (for the client's times).

    With Sunshine's send times on the client's clock (the network stages), the header going out and the last packet
    going out are placed too, so the network shows on its own. Sunshine sends while it is still encoding, so these
    interleave with the packets arriving; one that doesn't fall between its neighbours (a frame sent whole before its
    first packet arrived) is left out, and its time stays with the segment around it.
    """
    capture = m(HOST_TO_CAPTURE)
    if capture is None:
        return []
    points = [("capture", capture)]
    client_present = m(CAPTURE_TO_CLIENT_PRESENT)
    if client_present is None:
        return points
    client_present += capture
    first = client_present - m(FIRST_TO_CLIENT_PRESENT) if m(FIRST_TO_CLIENT_PRESENT) is not None else None
    if first is None and m(CAPTURE_TO_FIRST) is not None:
        first = capture + m(CAPTURE_TO_FIRST)
    last = capture + m(CAPTURE_TO_LAST) if m(CAPTURE_TO_LAST) is not None else (
        first + m(FIRST_TO_LAST) if first is not None and m(FIRST_TO_LAST) is not None else None)
    handover = last + m(LAST_TO_HANDOVER) if last is not None and m(LAST_TO_HANDOVER) is not None else None
    gpu = handover + m(HANDOVER_TO_GPU) if handover is not None and m(HANDOVER_TO_GPU) is not None else None
    # Sunshine's send times, placed from the network's own medians so they line up with the packets' arrival
    header = first - m(NETWORK_HEADER) if first is not None and m(NETWORK_HEADER) is not None else None
    sent = last - m(NETWORK_LAST) if last is not None and m(NETWORK_LAST) is not None else None
    if header is not None and not capture < header < first:
        header = None
    if sent is not None and not first < sent < last:
        sent = None
    for name, value in (("header sent", header), ("first packet arrives", first), ("last sent", sent),
                        ("last packet arrives", last), ("decoder hands it over", handover),
                        ("GPU decode and draw done", gpu)):
        if value is not None:
            points.append((name, value))
    points.append(("client present", client_present))
    return points


SEGMENT_NAMES = {
    ("host present", "capture"): ("Host present → capture", HOST),
    ("capture", "header sent"): ("Capture → first data sent", HOST),
    ("header sent", "first packet arrives"): ("Network: first data sent → first packet arrives", NETWORK),
    ("capture", "first packet arrives"): ("Capture → first packet arrives", HOST),
    ("first packet arrives", "last sent"): ("Rest of the frame encoded and sent", HOST),
    ("last sent", "last packet arrives"): ("Network: last sent → last packet arrives", NETWORK),
    ("first packet arrives", "last packet arrives"): ("First → last packet", HOST),
    ("last packet arrives", "decoder hands it over"): ("Last packet → decoder hands it over", CLIENT),
    ("decoder hands it over", "GPU decode and draw done"): ("Decoder → GPU decode and draw done", CLIENT),
    ("GPU decode and draw done", "client present"): ("Pacer hold → client present", CLIENT),
    ("client present", "photon"): ("Client present → photon", DISPLAY),
}


def segments(m, direction, local=False):
    """
    The run's path for frames turning white or black, as (name, phase, ms) from the host present to the photon,
    adding up to the measured host present -> photon median. A run not broken down is one segment; a local run (the
    test app on the client, no stream) is all display.
    """
    total = m(f"frames_to_{direction}")
    if total is None:
        return []
    if local:
        return [("Present → photon on the client", DISPLAY, total)]
    points = [("host present", 0.0)] + milestones(m)
    if len(points) == 1:
        return [("Host present → photon", WHOLE, total)]
    points.append(("photon", total))
    result = []
    for (a, ta), (b, tb) in zip(points, points[1:]):
        name, phase = SEGMENT_NAMES.get((a, b), (f"{a[0].upper()}{a[1:]} → {b}", WHOLE))
        if (a, b) == ("capture", "client present"):
            phase = HOST  # no client stages: Moonlight's capture to present, network and client together
            name = "Capture → client present (Moonlight)"
        elif b == "photon" and a == "capture":
            name, phase = "Capture → photon (network, client and display)", WHOLE
        result.append((name, phase, tb - ta))
    return result


def waterfall(m, local=False):
    """
    The run's path as (step, ms, ms after the host present) rows, when it is broken down: the steps both directions
    share, then the last step for each direction. [] for a run that isn't broken down.
    """
    black, white = segments(m, "black", local), segments(m, "white", local)
    paths = [(d, s) for d, s in (("black", black), ("white", white)) if len(s) > 1]
    if not paths:
        return []
    shared = paths[0][1][:-1]
    rows, total = [], 0.0
    for name, _, value in shared:
        total += value
        rows.append((name, value, total))
    for direction, segs in paths:
        name, _, value = segs[-1]
        rows.append((f"{name}, to {direction}", value, total + value))
    return rows


CHART_WIDTH, CHART_RIGHT = 760, 20


def _axis(aria_label, highest, left, height, top, bottom):
    """
    The opening of a chart's SVG with its vertical gridlines and ms scale from the host present, up to the next whole
    step above highest. Returns (x_of, parts): x_of maps ms to x, and parts is the SVG so far, to add to and close.
    """
    width, right = CHART_WIDTH, CHART_RIGHT
    step = 5 if highest <= 60 else 10
    top_value = step * (int(highest / step) + 1)
    x_of = lambda v: left + v / top_value * (width - left - right)
    parts = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(aria_label)}">']
    v = 0
    while v <= top_value + 1e-9:
        x = x_of(v)
        parts.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{height - bottom}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{height - bottom + 16}" text-anchor="middle">{v:g}</text>')
        v += step
    parts.append(f'<text class="tick" x="{width - right}" y="{height - 4}" text-anchor="end">ms after the host present</text>')
    return x_of, parts


def bar_chart(rows, label_width=170, note="Medians of each stage, so a bar adds up to its measured host present "
                                          "&rarr; photon median."):
    """
    An SVG of one stacked bar per row, from the host present to the photon, on one scale, with its legend. rows:
    (label, segments). Hover a segment for its stage.
    """
    rows = [(label, segs) for label, segs in rows if segs]
    if not rows:
        return ""
    width, left, right, row_h, top, bottom = CHART_WIDTH, label_width, CHART_RIGHT, 30, 8, 34
    height = top + bottom + row_h * len(rows)
    highest = max(sum(max(s[2], 0) for s in segs) for _, segs in rows)
    x_of, parts = _axis("Host present to photon, by stage", highest, left, height, top, bottom)
    for i, (label, segs) in enumerate(rows):
        y = top + i * row_h + 5
        h = row_h - 10
        parts.append(f'<text class="bar-label" x="{left - 8}" y="{y + h / 2 + 4:.1f}" text-anchor="end">{html.escape(label)}</text>')
        start = 0.0
        for name, phase, value in segs:
            x0, x1 = x_of(start), x_of(start + max(value, 0))
            tip = f"{name}: {value:.2f} ms (from {start:.2f} to {start + value:.2f})"
            # A 2 px surface gap between segments
            w = max(x1 - x0 - 2, 0.5)
            parts.append(f'<g class="hit" data-tip="{html.escape(tip)}"><rect class="seg {phase}" x="{x0:.1f}" y="{y:.1f}" '
                         f'width="{w:.1f}" height="{h}" rx="2"/>')
            if w > 34:
                parts.append(f'<text class="seg-label {phase}" x="{x0 + w / 2:.1f}" y="{y + h / 2 + 4:.1f}" '
                             f'text-anchor="middle">{value:.1f}</text>')
            parts.append("</g>")
            start += max(value, 0)
        parts.append(f'<text class="tick" x="{x_of(start) + 4:.1f}" y="{y + h / 2 + 4:.1f}">{start:.1f}</text>')
    parts.append("</svg>")
    used = {phase for _, segs in rows for _, phase, _ in segs}
    names = dict(PHASE_NAMES)
    if NETWORK in used:
        names[HOST] = "Host: capture, encode, send"
    legend = " &nbsp; ".join(f'<svg width="12" height="12"><rect width="12" height="12" rx="2" class="seg {p}" '
                             f'style="fill: var(--{PHASE_COLOURS[p]})"/></svg> {html.escape(names[p])}'
                             for p in (HOST, NETWORK, CLIENT, DISPLAY, WHOLE) if p in used)
    return "".join(parts) + f'<p class="legend">{legend}. Hover a segment for its stage. {note}</p>'


def source_rows(m, direction):
    """
    What each source measures on its own, on the host present's timeline, for frames turning white or black. Returns
    (rows, marks, notes): rows are (label, [(name, kind, start ms, ms)]) where kind is CAMERA, HOST (Sunshine),
    CLIENT (Moonlight) or DERIVED; marks are (name, ms) where the sources meet; notes explain anything drawn
    differently from what was measured. Empty without the camera's median or Sunshine's capture time, which places
    everything after the host present.

    The camera times the whole path; Sunshine, the host present to the capture and the frame's sending; Moonlight,
    the capture to its own present, through its clock sync with the host. What is left of the camera's time after
    Sunshine's and Moonlight's is worked out rather than measured: the client present to the photon with Moonlight's
    trace, or the capture to the photon without it.
    """
    total, capture = m(f"frames_to_{direction}"), m(HOST_TO_CAPTURE)
    if total is None or capture is None:
        return [], [], []
    rows = [("Camera", [(f"Host present → photon, to {direction} (camera)", CAMERA, 0.0, total)])]
    sunshine = [("Host present → capture (test app and Sunshine)", HOST, 0.0, capture)]
    if m(CAPTURE_TO_SENT) is not None:
        sunshine.append(("Capture → frame sent (Sunshine)", HOST, capture, m(CAPTURE_TO_SENT)))
    rows.append(("Sunshine", sunshine))
    marks, notes = [("capture", capture)], []
    client_present = m(CAPTURE_TO_CLIENT_PRESENT)
    if client_present is None:
        rest = total - capture
        derived = ("Capture → photon (camera minus Sunshine)", DERIVED, capture, max(rest, 0.0))
        rows.append(("Rest", [derived]))
        end = capture
    else:
        first = m(FIRST_TO_CLIENT_PRESENT)
        if first is not None and 0 < first < client_present:
            moonlight = [("Capture → first packet (Moonlight)", CLIENT, capture, client_present - first),
                         ("First packet → client present (Moonlight)", CLIENT, capture + client_present - first, first)]
        else:
            moonlight = [("Capture → client present (Moonlight)", CLIENT, capture, client_present)]
        end = capture + client_present
        rest = total - end
        moonlight.append(("Client present → photon (camera minus Sunshine and Moonlight)", DERIVED, end, max(rest, 0.0)))
        rows.append(("Moonlight", moonlight))
        marks.append(("client present", end))
    if rest < 0:
        notes.append(f"Sunshine's and Moonlight's spans end {-rest:.2f} ms after the camera's photon, so the clocks "
                     "they were placed with don't line up; the worked-out span is drawn empty.")
    return rows, marks, notes


def source_chart(m, direction="white", label_width=90):
    """
    An SVG of what the camera, Sunshine and Moonlight each measure (see source_rows), one bar each on one scale from
    the host present, with dashed lines where they meet, and its legend. "" when the run can't be placed.
    """
    rows, marks, notes = source_rows(m, direction)
    if not rows:
        return ""
    left, row_h, top, bottom = label_width, 30, 22, 34
    height = top + bottom + row_h * len(rows)
    highest = max(start + max(value, 0) for _, segs in rows for _, _, start, value in segs)
    x_of, parts = _axis("Host present to photon, by source", highest, left, height, top, bottom)
    parts.append('<defs><pattern id="hatch-derived" width="6" height="6" patternUnits="userSpaceOnUse" '
                 'patternTransform="rotate(45)"><rect class="hatch-bg" width="6" height="6"/>'
                 '<line class="hatch-line" x1="0" y1="0" x2="0" y2="6"/></pattern></defs>')
    for name, at in marks:
        x = x_of(at)
        parts.append(f'<line class="mark" x1="{x:.1f}" x2="{x:.1f}" y1="{top - 4}" y2="{height - bottom}"/>')
        parts.append(f'<text class="mark-label" x="{x:.1f}" y="{top - 8}" text-anchor="middle">{html.escape(name)}</text>')
    for i, (label, segs) in enumerate(rows):
        y = top + i * row_h + 5
        h = row_h - 10
        parts.append(f'<text class="bar-label" x="{left - 8}" y="{y + h / 2 + 4:.1f}" text-anchor="end">{html.escape(label)}</text>')
        for name, kind, start, value in segs:
            x0, x1 = x_of(start), x_of(start + max(value, 0))
            tip = f"{name}: {value:.2f} ms (from {start:.2f} to {start + value:.2f})"
            w = max(x1 - x0 - 2, 0.5)
            parts.append(f'<g class="hit" data-tip="{html.escape(tip)}"><rect class="seg {kind}" x="{x0:.1f}" y="{y:.1f}" '
                         f'width="{w:.1f}" height="{h}" rx="2"/>')
            if w > 34:
                parts.append(f'<text class="seg-label {kind}" x="{x0 + w / 2:.1f}" y="{y + h / 2 + 4:.1f}" '
                             f'text-anchor="middle">{value:.1f}</text>')
            parts.append("</g>")
        end = max(start + max(value, 0) for _, _, start, value in segs)
        parts.append(f'<text class="tick" x="{x_of(end) + 4:.1f}" y="{y + h / 2 + 4:.1f}">{end:.1f}</text>')
    parts.append("</svg>")
    kinds = {kind for _, segs in rows for _, kind, _, _ in segs}
    swatches = [(k, SOURCE_NAMES[k]) for k in (CAMERA, HOST, CLIENT) if k in kinds]
    rest = "Camera minus the others: client present → photon" if CLIENT in kinds else "Camera minus Sunshine: capture → photon"
    swatches.append((DERIVED, rest))
    legend = " &nbsp; ".join(f'<svg width="12" height="12"><rect width="12" height="12" rx="2" class="seg {k}"/></svg> '
                             f'{html.escape(name)}' for k, name in swatches)
    other = "black" if direction == "white" else "white"
    note = f"Medians for frames turning {direction}."
    if CLIENT in kinds:
        note += (" Moonlight&#39;s span starts at Sunshine&#39;s capture, placed on the host&#39;s clock through "
                 "Moonlight&#39;s clock sync.")
    if m(f"frames_to_{other}") is not None:
        note += (f" Frames turning {other} only differ in the camera&#39;s total and the worked-out span "
                 f"({m(f'frames_to_{other}') - m(f'frames_to_{direction}'):+.2f} ms here).")
    note = " ".join([note] + [html.escape(n) for n in notes])
    return "".join(parts) + f'<p class="legend">{legend}. Hover a segment for its stage. {note}</p>'
