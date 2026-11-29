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
"""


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


def bar_chart(rows, label_width=170, note="Medians of each stage, so a bar adds up to its measured host present "
                                          "&rarr; photon median."):
    """
    An SVG of one stacked bar per row, from the host present to the photon, on one scale, with its legend. rows:
    (label, segments). Hover a segment for its stage.
    """
    rows = [(label, segs) for label, segs in rows if segs]
    if not rows:
        return ""
    width, left, right, row_h, top, bottom = 760, label_width, 20, 30, 8, 34
    height = top + bottom + row_h * len(rows)
    highest = max(sum(max(s[2], 0) for s in segs) for _, segs in rows)
    step = 5 if highest <= 60 else 10
    top_value = step * (int(highest / step) + 1)
    x_of = lambda v: left + v / top_value * (width - left - right)
    parts = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="Host present to photon, by stage">']
    v = 0
    while v <= top_value + 1e-9:
        x = x_of(v)
        parts.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{height - bottom}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{height - bottom + 16}" text-anchor="middle">{v:g}</text>')
        v += step
    parts.append(f'<text class="tick" x="{width - right}" y="{height - 4}" text-anchor="end">ms after the host present</text>')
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
