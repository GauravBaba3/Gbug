/* Persistent AJAX upload, structured log builders, and built-in MediaRecorder on /new/. */
(function () {
    "use strict";

    var recordedFile = null;
    var previewUrl = null;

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

    function createRemoveButton(ariaLabel, onClick) {
        var btn = createEl("button", "btn btn-danger-ghost btn-sm builder-remove-btn", "\u00d7");
        btn.type = "button";
        btn.setAttribute("aria-label", ariaLabel);
        btn.addEventListener("click", onClick);
        return btn;
    }

    function updateEmptyHint(container, emptyMessage) {
        var existingHint = container.querySelector(".builder-empty");
        var hasRows = container.querySelector(".builder-row") !== null;
        if (!hasRows && !existingHint) {
            container.appendChild(createEl("div", "builder-empty muted small-text", emptyMessage));
        } else if (hasRows && existingHint) {
            existingHint.remove();
        }
    }

    /* ---------------- Console Logs Builder ---------------- */
    function addConsoleRow(initial) {
        var container = document.getElementById("console-rows");
        if (!container) {
            return;
        }
        var data = initial || {};
        var row = createEl("div", "builder-row builder-row-console");

        var levelSelect = createEl("select", "builder-console-level");
        levelSelect.setAttribute("aria-label", "Log level");
        ["log", "warn", "error"].forEach(function (lvl) {
            var opt = createEl("option", "", lvl);
            opt.value = lvl;
            if ((data.level || "log").toLowerCase() === lvl) {
                opt.selected = true;
            }
            levelSelect.appendChild(opt);
        });

        var msgInput = createEl("input", "builder-console-message mono");
        msgInput.type = "text";
        msgInput.placeholder = "Console message or stack trace...";
        msgInput.value = data.message || "";
        msgInput.setAttribute("aria-label", "Console message");

        var removeBtn = createRemoveButton("Remove console log", function () {
            row.remove();
            updateEmptyHint(container, "No console logs added.");
        });

        row.appendChild(levelSelect);
        row.appendChild(msgInput);
        row.appendChild(removeBtn);
        container.appendChild(row);
        updateEmptyHint(container, "No console logs added.");
        return msgInput;
    }

    function serializeConsoleRows() {
        var rows = document.querySelectorAll("#console-rows .builder-row-console");
        var out = [];
        rows.forEach(function (row) {
            var level = row.querySelector(".builder-console-level").value || "log";
            var message = (row.querySelector(".builder-console-message").value || "").trim();
            if (message) {
                out.push({
                    level: level,
                    timestamp: new Date().toISOString(),
                    message: message,
                });
            }
        });
        return JSON.stringify(out);
    }

    /* ---------------- Network Logs Builder ---------------- */
    function addNetworkRow(initial) {
        var container = document.getElementById("network-rows");
        if (!container) {
            return;
        }
        var data = initial || {};
        var row = createEl("div", "builder-row builder-row-network");

        var methodSelect = createEl("select", "builder-net-method mono");
        methodSelect.setAttribute("aria-label", "HTTP method");
        ["GET", "POST", "PUT", "PATCH", "DELETE"].forEach(function (m) {
            var opt = createEl("option", "", m);
            opt.value = m;
            if ((data.method || "GET").toUpperCase() === m) {
                opt.selected = true;
            }
            methodSelect.appendChild(opt);
        });

        var urlInput = createEl("input", "builder-net-url mono");
        urlInput.type = "text";
        urlInput.placeholder = "https://api.example.com/v1/resource";
        urlInput.value = data.url || "";
        urlInput.setAttribute("aria-label", "Request URL");

        var statusInput = createEl("input", "builder-net-status mono");
        statusInput.type = "number";
        statusInput.min = "0";
        statusInput.max = "599";
        statusInput.placeholder = "Status (200)";
        statusInput.value = data.status !== undefined && data.status !== null ? String(data.status) : "";
        statusInput.setAttribute("aria-label", "HTTP status code");

        var durationInput = createEl("input", "builder-net-duration mono");
        durationInput.type = "number";
        durationInput.min = "0";
        durationInput.placeholder = "Duration (ms)";
        durationInput.value = data.duration !== undefined && data.duration !== null ? String(data.duration) : "";
        durationInput.setAttribute("aria-label", "Duration in milliseconds");

        var removeBtn = createRemoveButton("Remove network log", function () {
            row.remove();
            updateEmptyHint(container, "No network logs added.");
        });

        row.appendChild(methodSelect);
        row.appendChild(urlInput);
        row.appendChild(statusInput);
        row.appendChild(durationInput);
        row.appendChild(removeBtn);
        container.appendChild(row);
        updateEmptyHint(container, "No network logs added.");
        return urlInput;
    }

    function serializeNetworkRows() {
        var rows = document.querySelectorAll("#network-rows .builder-row-network");
        var out = [];
        rows.forEach(function (row) {
            var method = row.querySelector(".builder-net-method").value || "GET";
            var url = (row.querySelector(".builder-net-url").value || "").trim();
            var statusRaw = row.querySelector(".builder-net-status").value;
            var durationRaw = row.querySelector(".builder-net-duration").value;
            if (url) {
                out.push({
                    method: method,
                    url: url,
                    status: statusRaw !== "" ? Number(statusRaw) : 0,
                    duration: durationRaw !== "" ? Number(durationRaw) : 0,
                });
            }
        });
        return JSON.stringify(out);
    }

    /* ---------------- Device Info Builder ---------------- */
    function addDeviceRow(initial) {
        var container = document.getElementById("device-rows");
        if (!container) {
            return;
        }
        var data = initial || {};
        var row = createEl("div", "builder-row builder-row-device");

        var keyInput = createEl("input", "builder-device-key mono");
        keyInput.type = "text";
        keyInput.placeholder = "Key (e.g. browser)";
        keyInput.value = data.key || "";
        keyInput.setAttribute("aria-label", "Device property key");

        var valInput = createEl("input", "builder-device-value mono");
        valInput.type = "text";
        valInput.placeholder = "Value (e.g. Chrome 131)";
        valInput.value = data.value !== undefined && data.value !== null ? String(data.value) : "";
        valInput.setAttribute("aria-label", "Device property value");

        var removeBtn = createRemoveButton("Remove device field", function () {
            row.remove();
            updateEmptyHint(container, "No device metadata added.");
        });

        row.appendChild(keyInput);
        row.appendChild(valInput);
        row.appendChild(removeBtn);
        container.appendChild(row);
        updateEmptyHint(container, "No device metadata added.");
        return keyInput;
    }

    function setDeviceRowsFromObject(obj) {
        var container = document.getElementById("device-rows");
        if (!container) {
            return;
        }
        container.textContent = "";
        Object.keys(obj).forEach(function (k) {
            addDeviceRow({ key: k, value: obj[k] });
        });
        updateEmptyHint(container, "No device metadata added.");
    }

    function serializeDeviceRows() {
        var rows = document.querySelectorAll("#device-rows .builder-row-device");
        var out = {};
        rows.forEach(function (row) {
            var key = (row.querySelector(".builder-device-key").value || "").trim();
            var val = row.querySelector(".builder-device-value").value || "";
            if (key) {
                out[key] = val;
            }
        });
        return JSON.stringify(out);
    }

    function detectBrowserLabel(ua) {
        var match =
            ua.match(/(Edg|Chrome|Firefox|Safari)\/([\d.]+)/i) ||
            ua.match(/(OPR)\/([\d.]+)/i);
        if (!match) {
            return "Unknown Browser";
        }
        var name = match[1] === "Edg" ? "Edge" : match[1] === "OPR" ? "Opera" : match[1];
        return name + " " + match[2];
    }

    function detectOsLabel(ua, platform) {
        if (/Windows NT/i.test(ua)) {
            return "Windows";
        }
        if (/Mac OS X/i.test(ua)) {
            return "macOS";
        }
        if (/Android/i.test(ua)) {
            return "Android";
        }
        if (/iPhone|iPad|iPod/i.test(ua)) {
            return "iOS";
        }
        if (/Linux/i.test(ua)) {
            return "Linux";
        }
        return platform || "Unknown OS";
    }

    function initBuilders() {
        var consoleContainer = document.getElementById("console-rows");
        var networkContainer = document.getElementById("network-rows");
        var deviceContainer = document.getElementById("device-rows");

        if (consoleContainer) {
            updateEmptyHint(consoleContainer, "No console logs added.");
        }
        if (networkContainer) {
            updateEmptyHint(networkContainer, "No network logs added.");
        }
        if (deviceContainer) {
            updateEmptyHint(deviceContainer, "No device metadata added.");
        }

        var addConsoleBtn = document.getElementById("add-console-btn");
        if (addConsoleBtn) {
            addConsoleBtn.addEventListener("click", function () {
                var input = addConsoleRow();
                if (input) {
                    input.focus();
                }
            });
        }

        var addNetworkBtn = document.getElementById("add-network-btn");
        if (addNetworkBtn) {
            addNetworkBtn.addEventListener("click", function () {
                var input = addNetworkRow();
                if (input) {
                    input.focus();
                }
            });
        }

        var addDeviceBtn = document.getElementById("add-device-btn");
        if (addDeviceBtn) {
            addDeviceBtn.addEventListener("click", function () {
                var input = addDeviceRow();
                if (input) {
                    input.focus();
                }
            });
        }

        var autofillBtn = document.getElementById("autofill-device-btn");
        if (autofillBtn) {
            autofillBtn.addEventListener("click", function () {
                var ua = navigator.userAgent || "";
                setDeviceRowsFromObject({
                    browser: detectBrowserLabel(ua),
                    os: detectOsLabel(ua, navigator.platform || ""),
                    viewport: window.innerWidth + "x" + window.innerHeight,
                    userAgent: ua,
                });
            });
        }
    }

    /* ---------------- Sample Data Filler ---------------- */
    function initSampleFiller() {
        var fillBtn = document.getElementById("fill-sample-btn");
        if (!fillBtn) {
            return;
        }

        fillBtn.addEventListener("click", function () {
            var titleEl = document.getElementById("id_title");
            var urlEl = document.getElementById("id_page_url");
            var reasonEl = document.getElementById("id_reason_context");
            var descEl = document.getElementById("id_description");

            if (titleEl && !titleEl.value.trim()) {
                titleEl.value = "Checkout API returns 500 on submit";
            }
            if (urlEl && !urlEl.value.trim()) {
                urlEl.value =
                    "https://shop.example.com/checkout?access_token=tok_sample_123";
            }
            if (reasonEl && !reasonEl.value.trim()) {
                reasonEl.value =
                    "Expected: Submitting checkout creates an order and redirects to confirmation.\n" +
                    "Actual: Server responds with HTTP 500 and orderId is undefined.\n" +
                    "Steps:\n1. Add item to cart.\n2. Click Pay Now.\n3. Observe network 500 error.";
            }
            if (descEl && !descEl.value.trim()) {
                descEl.value =
                    "Manual test upload verifying session playback and server-side secret redaction.";
            }

            var consoleContainer = document.getElementById("console-rows");
            if (consoleContainer) {
                consoleContainer.textContent = "";
                addConsoleRow({
                    level: "log",
                    message:
                        "Initializing checkout flow with Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
                });
                addConsoleRow({
                    level: "warn",
                    message: "Slow response detected from /api/v1/cart",
                });
                addConsoleRow({
                    level: "error",
                    message:
                        "Uncaught TypeError: Cannot read properties of undefined (reading 'orderId')",
                });
            }

            var networkContainer = document.getElementById("network-rows");
            if (networkContainer) {
                networkContainer.textContent = "";
                addNetworkRow({
                    method: "GET",
                    url: "https://shop.example.com/api/v1/session?token=sample_tok_999",
                    status: 200,
                    duration: 84,
                });
                addNetworkRow({
                    method: "POST",
                    url: "https://shop.example.com/api/v1/checkout?api_key=live_api_key_999",
                    status: 500,
                    duration: 412,
                });
            }

            setDeviceRowsFromObject({
                browser: "Chrome 131.0",
                os: "Linux x86_64",
                viewport: "1440x900",
                userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
                authorization: "Bearer dummy-secret-to-redact",
                password: "sample-password-123",
            });
        });
    }

    /* ---------------- Screen Recorder ---------------- */
    function formatTimer(seconds) {
        var mins = String(Math.floor(seconds / 60)).padStart(2, "0");
        var secs = String(seconds % 60).padStart(2, "0");
        return mins + ":" + secs;
    }

    function pickSupportedMimeType() {
        if (typeof MediaRecorder === "undefined") {
            return "";
        }
        var candidates = [
            "video/webm;codecs=vp9",
            "video/webm;codecs=vp8",
            "video/webm",
            "video/mp4",
        ];
        for (var i = 0; i < candidates.length; i++) {
            if (MediaRecorder.isTypeSupported(candidates[i])) {
                return candidates[i];
            }
        }
        return "";
    }

    function initScreenRecorder() {
        var startBtn = document.getElementById("start-record-btn");
        var stopBtn = document.getElementById("stop-record-btn");
        var timerEl = document.getElementById("recorder-timer");
        var statusEl = document.getElementById("recorder-status");
        var previewWrap = document.getElementById("recorder-preview-wrap");
        var previewVideo = document.getElementById("recorder-preview");
        var fileInput = document.getElementById("id_video_file");

        if (!startBtn || !stopBtn || !fileInput) {
            return;
        }

        fileInput.addEventListener("change", function () {
            if (fileInput.files && fileInput.files.length > 0) {
                recordedFile = null;
                if (previewWrap && previewVideo) {
                    previewWrap.hidden = true;
                    previewVideo.removeAttribute("src");
                }
                if (statusEl) {
                    statusEl.textContent =
                        "Selected file: " + fileInput.files[0].name;
                }
            }
        });

        if (
            !navigator.mediaDevices ||
            typeof navigator.mediaDevices.getDisplayMedia !== "function" ||
            typeof MediaRecorder === "undefined"
        ) {
            startBtn.disabled = true;
            if (statusEl) {
                statusEl.textContent =
                    "Browser screen recording is unavailable here; select a .webm or .mp4 file below.";
            }
            return;
        }

        var mediaRecorder = null;
        var stream = null;
        var chunks = [];
        var timerInterval = null;
        var elapsedSeconds = 0;

        function resetTimer() {
            if (timerInterval) {
                window.clearInterval(timerInterval);
                timerInterval = null;
            }
            elapsedSeconds = 0;
            if (timerEl) {
                timerEl.textContent = "00:00";
                timerEl.hidden = true;
            }
        }

        function stopStreamTracks() {
            if (stream) {
                stream.getTracks().forEach(function (track) {
                    track.stop();
                });
                stream = null;
            }
        }

        startBtn.addEventListener("click", function () {
            navigator.mediaDevices
                .getDisplayMedia({ video: true, audio: false })
                .then(function (capturedStream) {
                    stream = capturedStream;
                    chunks = [];

                    var mimeType = pickSupportedMimeType();
                    var options = mimeType ? { mimeType: mimeType } : undefined;
                    mediaRecorder = new MediaRecorder(stream, options);

                    mediaRecorder.addEventListener("dataavailable", function (evt) {
                        if (evt.data && evt.data.size > 0) {
                            chunks.push(evt.data);
                        }
                    });

                    mediaRecorder.addEventListener("stop", function () {
                        resetTimer();
                        stopStreamTracks();
                        startBtn.hidden = false;
                        stopBtn.hidden = true;

                        if (chunks.length === 0) {
                            if (statusEl) {
                                statusEl.textContent =
                                    "Recording stopped with no video frames captured.";
                            }
                            return;
                        }

                        var actualMime =
                            (mediaRecorder && mediaRecorder.mimeType) ||
                            mimeType ||
                            "video/webm";
                        var isMp4 = actualMime.toLowerCase().indexOf("mp4") !== -1;
                        var ext = isMp4 ? ".mp4" : ".webm";
                        var filename = "screen-recording" + ext;
                        var blob = new Blob(chunks, {
                            type: isMp4 ? "video/mp4" : "video/webm",
                        });
                        var file = new File([blob], filename, {
                            type: blob.type,
                        });

                        recordedFile = file;

                        if (typeof DataTransfer !== "undefined") {
                            var dt = new DataTransfer();
                            dt.items.add(file);
                            fileInput.files = dt.files;
                        }

                        if (previewVideo && previewWrap) {
                            if (previewUrl) {
                                URL.revokeObjectURL(previewUrl);
                            }
                            previewUrl = URL.createObjectURL(blob);
                            previewVideo.src = previewUrl;
                            previewWrap.hidden = false;
                        }

                        if (statusEl) {
                            var sizeMb = (blob.size / (1024 * 1024)).toFixed(2);
                            statusEl.textContent =
                                "Attached " + filename + " (" + sizeMb + " MB). Preserved across validation retries.";
                        }
                    });

                    var videoTrack = stream.getVideoTracks()[0];
                    if (videoTrack) {
                        videoTrack.addEventListener("ended", function () {
                            if (
                                mediaRecorder &&
                                mediaRecorder.state !== "inactive"
                            ) {
                                mediaRecorder.stop();
                            }
                        });
                    }

                    mediaRecorder.start(250);
                    startBtn.hidden = true;
                    stopBtn.hidden = false;
                    if (timerEl) {
                        timerEl.hidden = false;
                        timerEl.textContent = "00:00";
                    }
                    if (statusEl) {
                        statusEl.textContent =
                            "Recording screen... Click Stop Recording when finished.";
                    }
                    timerInterval = window.setInterval(function () {
                        elapsedSeconds += 1;
                        if (timerEl) {
                            timerEl.textContent = formatTimer(elapsedSeconds);
                        }
                    }, 1000);
                })
                .catch(function (err) {
                    stopStreamTracks();
                    if (statusEl) {
                        statusEl.textContent =
                            err && err.name === "NotAllowedError"
                                ? "Screen recording permission was cancelled."
                                : "Could not start screen recording. Choose a file manually below.";
                    }
                });
        });

        stopBtn.addEventListener("click", function () {
            if (mediaRecorder && mediaRecorder.state !== "inactive") {
                mediaRecorder.stop();
            }
        });
    }

    /* ---------------- Persistent AJAX Form Submission ---------------- */
    function clearValidationErrors() {
        var banner = document.getElementById("form-error-banner");
        if (banner) {
            banner.hidden = true;
            banner.textContent = "";
        }
        document.querySelectorAll("[data-error-for]").forEach(function (el) {
            el.textContent = "";
        });
    }

    function showValidationErrors(message, errors) {
        var banner = document.getElementById("form-error-banner");
        if (banner) {
            banner.textContent = message || "Please fix the highlighted errors.";
            banner.hidden = false;
            banner.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }

        if (errors && typeof errors === "object") {
            Object.keys(errors).forEach(function (fieldName) {
                var target = document.querySelector(
                    '[data-error-for="' + fieldName + '"]'
                );
                if (target) {
                    var list = Array.isArray(errors[fieldName])
                        ? errors[fieldName]
                        : [errors[fieldName]];
                    target.textContent = list.join(" ");
                }
            });
        }
    }

    function initAjaxSubmit() {
        var form = document.getElementById("new-bug-form");
        if (!form) {
            return;
        }
        // Use server-backed AJAX validation so recordedFile stays intact on error.
        form.noValidate = true;

        form.addEventListener("submit", function (event) {
            event.preventDefault();
            clearValidationErrors();

            var submitBtn = document.getElementById("submit-bug-btn");
            var fileInput = document.getElementById("id_video_file");
            var csrfInput = form.querySelector('input[name="csrfmiddlewaretoken"]');

            var consoleJson = serializeConsoleRows();
            var networkJson = serializeNetworkRows();
            var deviceJson = serializeDeviceRows();

            var hiddenConsole = document.getElementById("id_console_logs");
            var hiddenNetwork = document.getElementById("id_network_logs");
            var hiddenDevice = document.getElementById("id_device_info");
            if (hiddenConsole) {
                hiddenConsole.value = consoleJson;
            }
            if (hiddenNetwork) {
                hiddenNetwork.value = networkJson;
            }
            if (hiddenDevice) {
                hiddenDevice.value = deviceJson;
            }

            var formData = new FormData(form);
            formData.set("console_logs", consoleJson);
            formData.set("network_logs", networkJson);
            formData.set("device_info", deviceJson);

            if (recordedFile) {
                formData.set("video_file", recordedFile, recordedFile.name);
            } else if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
                formData.delete("video_file");
            }

            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.textContent = "Uploading...";
            }

            fetch(form.action, {
                method: "POST",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                    Accept: "application/json",
                    "X-CSRFToken": csrfInput ? csrfInput.value : "",
                },
                body: formData,
            })
                .then(function (resp) {
                    return resp
                        .json()
                        .catch(function () {
                            return { ok: false, message: "Server returned an unexpected response." };
                        })
                        .then(function (data) {
                            if (resp.ok && data.ok && data.redirect_url) {
                                recordedFile = null;
                                if (previewUrl) {
                                    URL.revokeObjectURL(previewUrl);
                                    previewUrl = null;
                                }
                                window.location.assign(data.redirect_url);
                                return;
                            }
                            showValidationErrors(
                                data.message || "Validation failed. Your recording is still attached.",
                                data.errors || {}
                            );
                        });
                })
                .catch(function () {
                    showValidationErrors(
                        "Network error while uploading. Your recording is still attached — please try again.",
                        {}
                    );
                })
                .finally(function () {
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.textContent = "Create Bug Report";
                    }
                });
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        initBuilders();
        initSampleFiller();
        initScreenRecorder();
        initAjaxSubmit();
    });
})();
