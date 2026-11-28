/* Sign-up and role-request forms: show the work-detail fields the chosen role needs,
   and check whether a username is free while it is typed. */
(function () {
  var form = document.querySelector("[data-role-form]");
  if (!form) return;
  var rules = JSON.parse(document.getElementById("role-rules").textContent);
  var box = form.querySelector("[data-verify-box]");
  var agree = form.querySelector("[data-agree]");
  var submit = form.querySelector("[data-submit-label]");

  function update() {
    var checked = form.querySelector("input[name=role]:checked");
    var role = checked ? checked.value : null;
    var rule = role ? rules[role] : null;
    if (box) box.hidden = !rule;
    if (agree) agree.hidden = !rule;
    if (submit) submit.textContent = rule ? "Create account and send for review" : "Create account";
    if (!rule) return;
    box.querySelectorAll("[data-vfield]").forEach(function (wrap) {
      var name = wrap.getAttribute("data-vfield");
      var required = rule.required.indexOf(name) !== -1;
      var visible = required || rule.optional.indexOf(name) !== -1 || name === "invite_code";
      wrap.hidden = !visible;
      var label = wrap.querySelector("label");
      if (label) label.textContent = rule.labels[name] || label.getAttribute("data-default-label");
      var star = wrap.querySelector("[data-req-star]");
      if (star) star.hidden = !required;
      var input = wrap.querySelector("input, select, textarea");
      if (input) input.setAttribute("aria-required", required ? "true" : "false");
    });
  }
  form.querySelectorAll("input[name=role]").forEach(function (r) { r.addEventListener("change", update); });
  update();

  // ----- Live username check -----
  var input = form.querySelector("input[name=username]");
  var status = form.querySelector("[data-username-status]");
  if (!input || !status || !window.ERIMS_USERNAME_URL) return;
  var timer = null, last = "";
  input.addEventListener("input", function () {
    clearTimeout(timer);
    var value = input.value.trim();
    if (value.length < 3) { status.textContent = ""; status.className = "username-status"; return; }
    timer = setTimeout(function () {
      if (value === last) return;
      last = value;
      fetch(window.ERIMS_USERNAME_URL + "?username=" + encodeURIComponent(value), { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (input.value.trim() !== data.username) return;
          status.textContent = data.message;
          status.className = "username-status " + (data.available ? "ok" : "taken");
        })
        .catch(function () { status.textContent = ""; });
    }, 350);
  });
})();
