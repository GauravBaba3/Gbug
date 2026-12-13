/* Shared UI helpers: avatar dropdown menu, live avatar preview, clipboard copy, confirm dialogs, flash dismissal. */
(function () {
    "use strict";

    function copyTextToClipboard(text) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text);
        }
        return new Promise(function (resolve, reject) {
            var helper = document.createElement("textarea");
            helper.value = text;
            helper.setAttribute("readonly", "");
            helper.style.position = "fixed";
            helper.style.opacity = "0";
            document.body.appendChild(helper);
            helper.select();
            try {
                var ok = document.execCommand("copy");
                document.body.removeChild(helper);
                if (ok) {
                    resolve();
                } else {
                    reject(new Error("Copy command failed"));
                }
            } catch (err) {
                document.body.removeChild(helper);
                reject(err);
            }
        });
    }

    function initUserMenu() {
        var btn = document.getElementById("user-menu-btn");
        var menu = document.getElementById("user-menu-dropdown");
        if (!btn || !menu) {
            return;
        }

        function closeMenu() {
            menu.hidden = true;
            btn.setAttribute("aria-expanded", "false");
        }

        function openMenu() {
            menu.hidden = false;
            btn.setAttribute("aria-expanded", "true");
        }

        btn.addEventListener("click", function (event) {
            event.stopPropagation();
            if (menu.hidden) {
                openMenu();
            } else {
                closeMenu();
            }
        });

        document.addEventListener("click", function (event) {
            if (!menu.hidden && !event.target.closest(".user-menu-wrap")) {
                closeMenu();
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !menu.hidden) {
                closeMenu();
                btn.focus();
            }
        });
    }

    function initAvatarPreview() {
        var inputs = document.querySelectorAll("[data-avatar-preview]");
        inputs.forEach(function (input) {
            input.addEventListener("change", function () {
                var targetId = input.getAttribute("data-avatar-preview");
                var container = document.getElementById(targetId);
                if (!container || !input.files || !input.files[0]) {
                    return;
                }
                var file = input.files[0];
                if (!/^image\/(jpeg|png|webp)$/i.test(file.type)) {
                    return;
                }
                var objectUrl = URL.createObjectURL(file);
                container.textContent = "";
                var img = document.createElement("img");
                img.className = "avatar-img";
                img.alt = "Selected profile photo preview";
                img.src = objectUrl;
                img.addEventListener("load", function () {
                    URL.revokeObjectURL(objectUrl);
                });
                container.appendChild(img);
            });
        });
    }

    function initSettingsTabs() {
        var tabBtns = document.querySelectorAll(".settings-tab[data-settings-tab]");
        if (!tabBtns.length) {
            return;
        }
        var panels = document.querySelectorAll(".settings-tabpanel");

        tabBtns.forEach(function (btn) {
            btn.addEventListener("click", function () {
                var targetId = btn.getAttribute("data-settings-tab");
                tabBtns.forEach(function (other) {
                    var active = other === btn;
                    other.classList.toggle("is-active", active);
                    other.setAttribute("aria-selected", active ? "true" : "false");
                });
                panels.forEach(function (panel) {
                    var active = panel.id === targetId;
                    panel.classList.toggle("is-active", active);
                    panel.hidden = !active;
                });
            });
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        initUserMenu();
        initAvatarPreview();
        initSettingsTabs();
    });

    document.addEventListener("click", function (event) {
        var copyBtn = event.target.closest("[data-copy-url], [data-copy-text]");
        if (copyBtn) {
            var textToCopy = copyBtn.hasAttribute("data-copy-text")
                ? copyBtn.getAttribute("data-copy-text") || ""
                : new URL(
                      copyBtn.getAttribute("data-copy-url") || "",
                      window.location.origin
                  ).href;
            var originalText = copyBtn.textContent;

            copyTextToClipboard(textToCopy)
                .then(function () {
                    copyBtn.textContent = "Copied!";
                    window.setTimeout(function () {
                        copyBtn.textContent = originalText;
                    }, 1600);
                })
                .catch(function () {
                    window.prompt("Copy value:", textToCopy);
                });
            return;
        }

        var dismissBtn = event.target.closest("[data-dismiss-flash]");
        if (dismissBtn) {
            var flash = dismissBtn.closest(".flash");
            if (flash) {
                flash.remove();
            }
        }
    });

    document.addEventListener("submit", function (event) {
        var form = event.target.closest("form[data-confirm]");
        if (!form) {
            return;
        }
        var message = form.getAttribute("data-confirm") || "Are you sure?";
        if (!window.confirm(message)) {
            event.preventDefault();
        }
    });
})();
