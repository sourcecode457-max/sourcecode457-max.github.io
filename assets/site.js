// Site behaviour: mobile menu and the contact form.
// The contact form builds an email in the visitor's own email app. Nothing is sent or stored by this site.
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  // === MOBILE MENU ===
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.getElementById("site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // === CONTACT FORM ===
  var form = document.getElementById("inquiry-form");
  if (!form) {
    return;
  }

  var EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  var RULES = [
    { id: "f-type", label: "Inquiry type", required: "Choose an inquiry type." },
    { id: "f-company", label: "Company", required: "Enter your company name." },
    { id: "f-email", label: "Work email", required: "Enter your work email address.",
      pattern: EMAIL_PATTERN, invalid: "Enter an email address in the form name@company.com." },
    { id: "f-category", label: "Facility category", required: "Enter the facility category or categories you need." },
    { id: "f-volume", label: "Approximate record count", required: "Choose an approximate record count." },
    { id: "f-geography", label: "Geography", required: "Enter the states or regions you need." },
    { id: "f-fields", label: "Required fields", required: "List the fields you need." },
    { id: "f-use", label: "Intended use", required: "Describe how you plan to use the data." },
    { id: "f-message", label: "Message" }
  ];

  var resultBox = document.getElementById("inquiry-result");
  var resultText = document.getElementById("inquiry-result-text");
  var inquiryText = document.getElementById("inquiry-text");
  var copyButton = document.getElementById("inquiry-copy");
  var copyStatus = document.getElementById("inquiry-copy-status");
  var targetEmail = (form.getAttribute("data-email") || "").trim();

  // --- Input: read the link's query string to pre-select the inquiry type and category.
  function prefillFromQuery() {
    var params = new URLSearchParams(window.location.search);
    setSelect("f-type", params.get("intent"));
    setSelect("f-volume", params.get("volume"));
  }

  function setSelect(id, value) {
    var select = document.getElementById(id);
    if (!select || !value) {
      return;
    }
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value === value) {
        select.selectedIndex = i;
        return;
      }
    }
  }

  function valueOf(id) {
    var el = document.getElementById(id);
    return el ? el.value.trim() : "";
  }

  function labelOf(id) {
    var el = document.getElementById(id);
    if (el && el.tagName === "SELECT" && el.selectedIndex >= 0) {
      return el.options[el.selectedIndex].text;
    }
    return valueOf(id);
  }

  // --- Logic: validate, then compose the email text.
  function validate() {
    var firstInvalid = null;
    RULES.forEach(function (rule) {
      var el = document.getElementById(rule.id);
      var errorEl = document.getElementById(rule.id + "-error");
      if (!el) {
        return;
      }
      var value = el.value.trim();
      var message = "";
      if (rule.required && !value) {
        message = rule.required;
      } else if (rule.pattern && value && !rule.pattern.test(value)) {
        message = rule.invalid;
      }
      if (errorEl) {
        errorEl.textContent = message;
        errorEl.hidden = !message;
      }
      if (message) {
        el.setAttribute("aria-invalid", "true");
        firstInvalid = firstInvalid || el;
      } else {
        el.removeAttribute("aria-invalid");
      }
    });
    return firstInvalid;
  }

  function compose() {
    var lines = RULES.map(function (rule) {
      var value = labelOf(rule.id);
      return rule.label + ": " + (value || "(not given)");
    });
    return {
      subject: "Inquiry: " + labelOf("f-type") + " - " + valueOf("f-company"),
      body: lines.join("\n")
    };
  }

  // --- Output: open the email app, and always show the text so it can be copied.
  function showResult(message, body) {
    resultText.textContent = message;
    inquiryText.value = body;
    copyStatus.textContent = "";
    resultBox.hidden = false;
    resultBox.scrollIntoView({ block: "nearest" });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var firstInvalid = validate();
    if (firstInvalid) {
      resultBox.hidden = true;
      firstInvalid.focus();
      return;
    }
    var mail = compose();
    if (!targetEmail) {
      showResult("The business email address is not set up on this site yet. Copy the text below and send it once you have the address.", mail.body);
      return;
    }
    showResult("Your email app should open with the inquiry filled in. If it does not, copy the text below and send it to " + targetEmail + ".", mail.body);
    window.location.href = "mailto:" + targetEmail +
      "?subject=" + encodeURIComponent(mail.subject) +
      "&body=" + encodeURIComponent(mail.body);
  });

  if (copyButton) {
    copyButton.addEventListener("click", function () {
      var done = function () {
        copyStatus.textContent = "Copied.";
      };
      var fallback = function () {
        inquiryText.focus();
        inquiryText.select();
        copyStatus.textContent = "Press Ctrl+C to copy the selected text.";
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(inquiryText.value).then(done, fallback);
      } else {
        fallback();
      }
    });
  }

  prefillFromQuery();
})();
