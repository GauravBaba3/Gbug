/* Split-screen bug report inspector (strictly XSS-safe: textContent only). */
(function () {
    "use strict";

    var REDACTED_TOKEN = "[REDACTED]";

    function parseJsonScript(elementId, fallback) {
        var node = document.getElementById(elementId);
        if (!node) {
            return fallback;
        }
        try {
            var parsed = JSON.parse(node.textContent || "");
            return parsed !== null && parsed !== undefined ? parsed : fallback;
        } catch (_err) {
            return fallback;
        }
    }

    function createEl(tag, className, text) {
        var el = document.createElement(tag);
        if (className) {
            el.className = className;
        }
        if (text !== undefined && text !== null) {
            el.textContent = String(text);
        }
        return el;
    }

    function appendHighlightedText(container, rawText) {
        var text = String(rawText);
        if (!text.includes(REDACTED_TOKEN)) {
            container.appendChild(document.createTextNode(text));
            return;
        }
        var parts = text.split(REDACTED_TOKEN);
        parts.forEach(function (part, index) {
            if (part) {
                container.appendChild(document.createTextNode(part));
            }
            if (index < parts.length - 1) {
                container.appendChild(
                    createEl("span", "redacted-tag", REDACTED_TOKEN)
                );
            }
        });
    }

    function formatValue(value) {
        if (value === null || value === undefined) {
            return "";
        }
        if (typeof value === "string") {
            return value;
        }
        try {
            return JSON.stringify(value, null, 2);
        } catch (_err) {
            return String(value);
        }
    }

    function normalizeLogLevel(entry) {
        if (!entry || typeof entry !== "object") {
            return "log";
        }
        var raw = String(
            entry.level || entry.type || entry.severity || "log"
        ).toLowerCase();
        if (raw === "warning") {
            return "warn";
        }
        if (raw === "err" || raw === "exception" || raw === "fatal") {
            return "error";
        }
        return raw;
    }

    function extractLogMessage(entry) {
        if (typeof entry === "string") {
            return entry;
        }
        if (!entry || typeof entry !== "object") {
            return String(entry);
        }
        if (entry.message !== undefined && entry.message !== null) {
            return formatValue(entry.message);
        }
        if (entry.msg !== undefined && entry.msg !== null) {
            return formatValue(entry.msg);
        }
        if (entry.text !== undefined && entry.text !== null) {
            return formatValue(entry.text);
        }
        if (Array.isArray(entry.args)) {
            return entry.args
                .map(function (arg) {
                    return typeof arg === "string" ? arg : formatValue(arg);
                })
                .join(" ");
        }
        return formatValue(entry);
    }

    function extractLogTimestamp(entry) {
        if (!entry || typeof entry !== "object") {
            return "—";
        }
        var ts =
            entry.timestamp ??
            entry.time ??
            entry.ts ??
            entry.createdAt ??
            entry.created_at;
        if (ts === undefined || ts === null || ts === "") {
            return "—";
        }
        return String(ts);
    }

    function getLevelBadgeClass(level) {
        if (level === "error") {
            return "badge badge-error";
        }
        if (level === "warn") {
            return "badge badge-warn";
        }
        if (level === "info") {
            return "badge badge-info";
        }
        return "badge badge-neutral";
    }

    function renderConsoleLogs(logs, filterMode) {
        var container = document.getElementById("console-logs-container");
        var counter = document.getElementById("console-showing-count");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(logs) ? logs : [];
        var filtered = items.filter(function (entry) {
            if (filterMode === "all") {
                return true;
            }
            return normalizeLogLevel(entry) === filterMode;
        });

        if (counter) {
            counter.textContent =
                "Showing " + filtered.length + " of " + items.length;
        }

        if (filtered.length === 0) {
            var empty = createEl("div", "empty-inline");
            empty.appendChild(
                createEl(
                    "p",
                    "muted",
                    items.length === 0
                        ? "No console logs captured in this report."
                        : "No console logs match the selected filter."
                )
            );
            container.appendChild(empty);
            return;
        }

        filtered.forEach(function (entry) {
            var level = normalizeLogLevel(entry);
            var rowClass = "log-row";
            if (level === "error") {
                rowClass += " log-row-error";
            } else if (level === "warn") {
                rowClass += " log-row-warn";
            }

            var row = createEl("div", rowClass);
            row.appendChild(
                createEl("span", getLevelBadgeClass(level), level.toUpperCase())
            );
            row.appendChild(
                createEl("span", "log-time", extractLogTimestamp(entry))
            );

            var msgEl = createEl("pre", "log-message");
            appendHighlightedText(msgEl, extractLogMessage(entry));
            row.appendChild(msgEl);

            container.appendChild(row);
        });
    }

    function getStatusBadgeClass(statusValue) {
        var code = Number(statusValue);
        if (Number.isNaN(code) || code <= 0 || code >= 500) {
            return "badge badge-error";
        }
        if (code >= 400) {
            return "badge badge-warn";
        }
        if (code >= 300) {
            return "badge badge-info";
        }
        if (code >= 200) {
            return "badge badge-success";
        }
        return "badge badge-neutral";
    }

    function formatDuration(entry) {
        var raw =
            entry.duration ??
            entry.durationMs ??
            entry.time ??
            entry.latency;
        if (raw === undefined || raw === null || raw === "") {
            return "—";
        }
        if (typeof raw === "number") {
            return Math.round(raw) + " ms";
        }
        return String(raw);
    }

    function appendDetailSection(parent, title, content) {
        if (
            content === undefined ||
            content === null ||
            content === "" ||
            (typeof content === "object" && Object.keys(content).length === 0)
        ) {
            return;
        }
        var wrapper = createEl("div");
        wrapper.appendChild(createEl("div", "detail-block-title", title));
        var pre = createEl("pre", "detail-pre");
        appendHighlightedText(pre, formatValue(content));
        wrapper.appendChild(pre);
        parent.appendChild(wrapper);
    }

    function renderNetworkLogs(logs) {
        var container = document.getElementById("network-logs-container");
        if (!container) {
            return;
        }
        container.textContent = "";

        var items = Array.isArray(logs) ? logs : [];
        if (items.length === 0) {
            var empty = createEl("div", "empty-inline");
            empty.appendChild(
                createEl("p", "muted", "No network logs captured in this report.")
            );
            container.appendChild(empty);
            return;
        }

        items.forEach(function (entry, idx) {
            var obj = entry && typeof entry === "object" ? entry : { entry: entry };
            var method = String(
                obj.method || (obj.request && obj.request.method) || "GET"
            ).toUpperCase();
            var url = String(
                obj.url || (obj.request && obj.request.url) || "—"
            );
            var status =
                obj.status ??
                obj.statusCode ??
                (obj.response && obj.response.status) ??
                "—";

            var item = createEl("div", "net-item");
            var summaryBtn = createEl("button", "net-summary");
            summaryBtn.type = "button";
            summaryBtn.setAttribute("aria-expanded", "false");

            summaryBtn.appendChild(createEl("span", "net-method", method));
            summaryBtn.appendChild(
                createEl("span", getStatusBadgeClass(status), String(status))
            );
            var urlSpan = createEl("span", "net-url", url);
            urlSpan.title = url;
            summaryBtn.appendChild(urlSpan);
            summaryBtn.appendChild(
                createEl("span", "net-duration", formatDuration(obj))
            );
            var chevron = createEl("span", "net-chevron", "▸");
            summaryBtn.appendChild(chevron);

            var details = createEl("div", "net-details");
            details.id = "net-detail-" + idx;
            details.hidden = true;

            appendDetailSection(details, "Request URL", url);
            appendDetailSection(
                details,
                "Request Headers",
                obj.requestHeaders ?? obj.request_headers ?? obj.headers
            );
            appendDetailSection(
                details,
                "Request Body",
                obj.requestBody ?? obj.request_body ?? obj.body
            );
            appendDetailSection(
                details,
                "Response Headers",
                obj.responseHeaders ?? obj.response_headers
            );
            appendDetailSection(
                details,
                "Response Body",
                obj.responseBody ?? obj.response_body ?? obj.response
            );

            if (details.childElementCount <= 1) {
                appendDetailSection(details, "Raw Entry", obj);
            }

            summaryBtn.addEventListener("click", function () {
                var expanded = summaryBtn.getAttribute("aria-expanded") === "true";
                summaryBtn.setAttribute("aria-expanded", expanded ? "false" : "true");
                details.hidden = expanded;
                chevron.textContent = expanded ? "▸" : "▾";
            });

            item.appendChild(summaryBtn);
            item.appendChild(details);
            container.appendChild(item);
        });
    }

    function renderDeviceInfo(deviceInfo) {
        var container = document.getElementById("device-info-container");
        if (!container) {
            return;
        }
        container.textContent = "";

        if (
            !deviceInfo ||
            typeof deviceInfo !== "object" ||
            Array.isArray(deviceInfo) ||
            Object.keys(deviceInfo).length === 0
        ) {
            var empty = createEl("div", "empty-inline");
            empty.appendChild(
                createEl("p", "muted", "No device metadata captured in this report.")
            );
            container.appendChild(empty);
            return;
        }

        var table = createEl("table", "kv-table");
        var tbody = createEl("tbody");

        Object.keys(deviceInfo).forEach(function (key) {
            var tr = createEl("tr");
            var th = createEl("th", "", key);
            var td = createEl("td");
            appendHighlightedText(td, formatValue(deviceInfo[key]));
            tr.appendChild(th);
            tr.appendChild(td);
            tbody.appendChild(tr);
        });

        table.appendChild(tbody);
        container.appendChild(table);
    }

    function initTabs() {
        var tabButtons = document.querySelectorAll(".tab-btn[data-tab]");
        var panels = {
            console: document.getElementById("tab-console"),
            network: document.getElementById("tab-network"),
            device: document.getElementById("tab-device"),
            activity: document.getElementById("tab-activity"),
        };

        function activateTab(target) {
            tabButtons.forEach(function (other) {
                var active = other.getAttribute("data-tab") === target;
                other.classList.toggle("is-active", active);
                other.setAttribute("aria-selected", active ? "true" : "false");
            });
            Object.keys(panels).forEach(function (key) {
                var panel = panels[key];
                if (!panel) {
                    return;
                }
                var active = key === target;
                panel.classList.toggle("is-active", active);
                panel.hidden = !active;
            });
        }

        tabButtons.forEach(function (btn) {
            btn.addEventListener("click", function () {
                activateTab(btn.getAttribute("data-tab"));
            });
        });

        var inspector = document.querySelector(".pane-inspector[data-active-tab]");
        if (inspector) {
            var initialTab = inspector.getAttribute("data-active-tab");
            if (initialTab && panels[initialTab]) {
                activateTab(initialTab);
            }
        }
    }

    function initConsoleFilters(consoleLogs) {
        var filterButtons = document.querySelectorAll(
            ".filter-btn[data-console-filter]"
        );
        filterButtons.forEach(function (btn) {
            btn.addEventListener("click", function () {
                var mode = btn.getAttribute("data-console-filter") || "all";
                filterButtons.forEach(function (other) {
                    other.classList.toggle("is-active", other === btn);
                });
                renderConsoleLogs(consoleLogs, mode);
            });
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        var consoleLogs = parseJsonScript("console-logs-data", []);
        var networkLogs = parseJsonScript("network-logs-data", []);
        var deviceInfo = parseJsonScript("device-info-data", {});

        initTabs();
        initConsoleFilters(consoleLogs);
        renderConsoleLogs(consoleLogs, "all");
        renderNetworkLogs(networkLogs);
        renderDeviceInfo(deviceInfo);
    });
})();
