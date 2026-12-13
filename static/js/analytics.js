/* Vanilla JS SVG analytics charts (zero external CDN, strict DOM textContent/createElementNS). */
(function () {
    "use strict";

    var SVG_NS = "http://www.w3.org/2000/svg";

    var STATUS_COLORS = {
        OPEN: "#38bdf8",
        IN_PROGRESS: "#fbbf24",
        RESOLVED: "#34d399",
        CLOSED: "#71717a",
    };

    var PRIORITY_COLORS = {
        CRITICAL: "#f87171",
        HIGH: "#fb923c",
        MEDIUM: "#fbbf24",
        LOW: "#71717a",
    };

    function parseAnalyticsData() {
        var el = document.getElementById("analytics-data");
        if (!el) {
            return null;
        }
        try {
            return JSON.parse(el.textContent || "{}");
        } catch (_err) {
            return null;
        }
    }

    function svgEl(tag, attrs, text) {
        var node = document.createElementNS(SVG_NS, tag);
        if (attrs) {
            Object.keys(attrs).forEach(function (k) {
                node.setAttribute(k, String(attrs[k]));
            });
        }
        if (text !== undefined && text !== null) {
            node.textContent = String(text);
        }
        return node;
    }

    function htmlEl(tag, className, text) {
        var node = document.createElement(tag);
        if (className) {
            node.className = className;
        }
        if (text !== undefined && text !== null) {
            node.textContent = String(text);
        }
        return node;
    }

    function renderOverTimeChart(series) {
        var container = document.getElementById("chart-over-time");
        var readout = document.getElementById("chart-over-time-readout");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(series) ? series : [];
        if (items.length === 0) {
            container.appendChild(htmlEl("p", "muted small-text", "No data available."));
            return;
        }

        var W = 540;
        var H = 176;
        var padL = 30;
        var padR = 14;
        var padT = 16;
        var padB = 28;
        var plotW = W - padL - padR;
        var plotH = H - padT - padB;

        var maxVal = Math.max(
            1,
            items.reduce(function (acc, item) {
                return Math.max(acc, Number(item.count || 0));
            }, 0)
        );

        var svg = svgEl("svg", {
            viewBox: "0 0 " + W + " " + H,
            class: "chart-svg",
            role: "img",
            "aria-label": "Bugs created over the last 14 days",
        });

        // Horizontal reference lines (0, mid, max)
        [0, 0.5, 1].forEach(function (ratio) {
            var y = padT + plotH * (1 - ratio);
            svg.appendChild(
                svgEl("line", {
                    x1: padL,
                    y1: y.toFixed(1),
                    x2: W - padR,
                    y2: y.toFixed(1),
                    stroke: "#27272a",
                    "stroke-width": "1",
                    "stroke-dasharray": ratio === 0 ? "none" : "3 3",
                })
            );
            var tickVal = Math.round(maxVal * ratio);
            if (ratio === 0 || ratio === 1 || maxVal >= 2) {
                svg.appendChild(
                    svgEl(
                        "text",
                        {
                            x: padL - 6,
                            y: (y + 3).toFixed(1),
                            "text-anchor": "end",
                            fill: "#71717a",
                            "font-size": "10",
                            "font-family": "var(--font-mono)",
                        },
                        tickVal
                    )
                );
            }
        });

        var stepX = items.length > 1 ? plotW / (items.length - 1) : plotW;
        var coords = items.map(function (item, idx) {
            var x = padL + idx * stepX;
            var y = padT + plotH - (Number(item.count || 0) / maxVal) * plotH;
            return { x: x, y: y, item: item };
        });

        var linePoints = coords
            .map(function (p) {
                return p.x.toFixed(1) + "," + p.y.toFixed(1);
            })
            .join(" ");

        var areaPath =
            "M " +
            coords[0].x.toFixed(1) +
            "," +
            (padT + plotH).toFixed(1) +
            " " +
            coords
                .map(function (p) {
                    return "L " + p.x.toFixed(1) + "," + p.y.toFixed(1);
                })
                .join(" ") +
            " L " +
            coords[coords.length - 1].x.toFixed(1) +
            "," +
            (padT + plotH).toFixed(1) +
            " Z";

        svg.appendChild(
            svgEl("path", {
                d: areaPath,
                fill: "rgba(56, 189, 248, 0.12)",
            })
        );

        svg.appendChild(
            svgEl("polyline", {
                points: linePoints,
                fill: "none",
                stroke: "#38bdf8",
                "stroke-width": "2",
                "stroke-linecap": "round",
                "stroke-linejoin": "round",
            })
        );

        coords.forEach(function (p, idx) {
            var dot = svgEl("circle", {
                cx: p.x.toFixed(1),
                cy: p.y.toFixed(1),
                r: "3.5",
                fill: "#09090b",
                stroke: "#38bdf8",
                "stroke-width": "2",
                class: "chart-dot",
            });
            dot.appendChild(
                svgEl(
                    "title",
                    null,
                    p.item.label + ": " + p.item.count + " report(s)"
                )
            );
            if (readout) {
                dot.addEventListener("mouseenter", function () {
                    readout.textContent =
                        p.item.label + ": " + p.item.count + " bug(s)";
                });
                dot.addEventListener("mouseleave", function () {
                    readout.textContent = "Daily count";
                });
            }
            svg.appendChild(dot);

            if (idx % 3 === 0 || idx === coords.length - 1) {
                svg.appendChild(
                    svgEl(
                        "text",
                        {
                            x: p.x.toFixed(1),
                            y: H - 8,
                            "text-anchor":
                                idx === coords.length - 1
                                    ? "end"
                                    : idx === 0
                                    ? "start"
                                    : "middle",
                            fill: "#71717a",
                            "font-size": "10",
                            "font-family": "var(--font-mono)",
                        },
                        p.item.label
                    )
                );
            }
        });

        container.appendChild(svg);
    }

    function renderStatusChart(statuses, total) {
        var container = document.getElementById("chart-by-status");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(statuses) ? statuses : [];
        var layout = htmlEl("div", "donut-layout");

        var size = 148;
        var cx = size / 2;
        var cy = size / 2;
        var r = 52;
        var circumference = 2 * Math.PI * r;

        var svg = svgEl("svg", {
            width: size,
            height: size,
            viewBox: "0 0 " + size + " " + size,
            class: "donut-svg",
            role: "img",
            "aria-label": "Bugs grouped by status",
        });

        svg.appendChild(
            svgEl("circle", {
                cx: cx,
                cy: cy,
                r: r,
                fill: "none",
                stroke: "#1f1f24",
                "stroke-width": "14",
            })
        );

        var offset = 0;
        if (total > 0) {
            items.forEach(function (item) {
                var count = Number(item.count || 0);
                if (count <= 0) {
                    return;
                }
                var segLen = (count / total) * circumference;
                svg.appendChild(
                    svgEl("circle", {
                        cx: cx,
                        cy: cy,
                        r: r,
                        fill: "none",
                        stroke: STATUS_COLORS[item.key] || "#71717a",
                        "stroke-width": "14",
                        "stroke-dasharray": segLen.toFixed(2) + " " + circumference.toFixed(2),
                        "stroke-dashoffset": (-offset).toFixed(2),
                        transform: "rotate(-90 " + cx + " " + cy + ")",
                    })
                );
                offset += segLen;
            });
        }

        svg.appendChild(
            svgEl(
                "text",
                {
                    x: cx,
                    y: cy - 2,
                    "text-anchor": "middle",
                    fill: "#fafafa",
                    "font-size": "20",
                    "font-weight": "600",
                    "font-family": "var(--font-sans)",
                },
                total
            )
        );
        svg.appendChild(
            svgEl(
                "text",
                {
                    x: cx,
                    y: cy + 15,
                    "text-anchor": "middle",
                    fill: "#71717a",
                    "font-size": "10",
                },
                "total"
            )
        );

        var legend = htmlEl("div", "chart-legend");
        items.forEach(function (item) {
            var row = htmlEl("div", "legend-row");
            var left = htmlEl("span", "legend-label-wrap");
            var swatch = htmlEl("span", "legend-swatch");
            swatch.style.backgroundColor = STATUS_COLORS[item.key] || "#71717a";
            left.appendChild(swatch);
            left.appendChild(htmlEl("span", "legend-label", item.label));

            var right = htmlEl(
                "span",
                "legend-val mono tabular-nums",
                item.count + " (" + Number(item.percentage || 0).toFixed(1) + "%)"
            );
            row.appendChild(left);
            row.appendChild(right);
            legend.appendChild(row);
        });

        layout.appendChild(svg);
        layout.appendChild(legend);
        container.appendChild(layout);
    }

    function renderPriorityChart(priorities) {
        var container = document.getElementById("chart-by-priority");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(priorities) ? priorities : [];
        var maxCount = Math.max(
            1,
            items.reduce(function (acc, item) {
                return Math.max(acc, Number(item.count || 0));
            }, 0)
        );

        var list = htmlEl("div", "bar-list");
        items.forEach(function (item) {
            var count = Number(item.count || 0);
            var pct = Math.round((count / maxCount) * 100);

            var row = htmlEl("div", "hbar-row");
            row.appendChild(htmlEl("span", "hbar-label", item.label));

            var track = htmlEl("div", "hbar-track");
            var fill = htmlEl("div", "hbar-fill");
            fill.style.width = pct + "%";
            fill.style.backgroundColor = PRIORITY_COLORS[item.key] || "#71717a";
            track.appendChild(fill);

            row.appendChild(track);
            row.appendChild(htmlEl("span", "hbar-count mono tabular-nums", count));
            list.appendChild(row);
        });

        container.appendChild(list);
    }

    function renderTeamWorkloadChart(contributors) {
        var container = document.getElementById("chart-team-workload");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(contributors) ? contributors : [];
        if (items.length === 0) {
            container.appendChild(
                htmlEl(
                    "p",
                    "muted small-text",
                    "No user-reported or assigned bugs yet."
                )
            );
            return;
        }

        var maxVal = Math.max(
            1,
            items.reduce(function (acc, item) {
                return Math.max(
                    acc,
                    Number(item.reported || 0),
                    Number(item.assigned || 0)
                );
            }, 0)
        );

        var keyRow = htmlEl("div", "workload-legend");
        var repKey = htmlEl("span", "legend-label-wrap");
        var repSwatch = htmlEl("span", "legend-swatch");
        repSwatch.style.backgroundColor = "#38bdf8";
        repKey.appendChild(repSwatch);
        repKey.appendChild(htmlEl("span", "small-text muted", "Reported"));

        var asgKey = htmlEl("span", "legend-label-wrap");
        var asgSwatch = htmlEl("span", "legend-swatch");
        asgSwatch.style.backgroundColor = "#34d399";
        asgKey.appendChild(asgSwatch);
        asgKey.appendChild(htmlEl("span", "small-text muted", "Assigned"));

        keyRow.appendChild(repKey);
        keyRow.appendChild(asgKey);
        container.appendChild(keyRow);

        var list = htmlEl("div", "workload-list");
        items.forEach(function (member) {
            var repCount = Number(member.reported || 0);
            var asgCount = Number(member.assigned || 0);

            var itemEl = htmlEl("div", "workload-item");
            var header = htmlEl("div", "workload-head");
            header.appendChild(htmlEl("span", "workload-name", member.username));
            header.appendChild(
                htmlEl(
                    "span",
                    "mono small-text muted tabular-nums",
                    repCount + " rep / " + asgCount + " asg"
                )
            );
            itemEl.appendChild(header);

            var bars = htmlEl("div", "workload-bars");
            var repTrack = htmlEl("div", "hbar-track hbar-track-sm");
            var repFill = htmlEl("div", "hbar-fill");
            repFill.style.width = Math.round((repCount / maxVal) * 100) + "%";
            repFill.style.backgroundColor = "#38bdf8";
            repTrack.appendChild(repFill);

            var asgTrack = htmlEl("div", "hbar-track hbar-track-sm");
            var asgFill = htmlEl("div", "hbar-fill");
            asgFill.style.width = Math.round((asgCount / maxVal) * 100) + "%";
            asgFill.style.backgroundColor = "#34d399";
            asgTrack.appendChild(asgFill);

            bars.appendChild(repTrack);
            bars.appendChild(asgTrack);
            itemEl.appendChild(bars);
            list.appendChild(itemEl);
        });

        container.appendChild(list);
    }

    document.addEventListener("DOMContentLoaded", function () {
        var data = parseAnalyticsData();
        if (!data) {
            return;
        }
        renderOverTimeChart(data.over_time);
        renderStatusChart(data.by_status, Number(data.total || 0));
        renderPriorityChart(data.by_priority);
        renderTeamWorkloadChart(data.team_workload);
    });
})();
