/* Small progressive enhancements. The site still works without JavaScript. */
(function () {
  "use strict";

  var body = document.body;
  var desktop = window.matchMedia("(min-width: 1100px)");

  // ---- Drawer menu (tablet and phone) ---------------------------------
  var toggle = document.getElementById("nav-toggle");
  var sidebar = document.getElementById("sidebar");
  var scrim = document.getElementById("scrim");
  var main = document.getElementById("main");

  // ---- Image carousel on the sign-in page ----------------------------
  var carousel = document.querySelector(".login-carousel");
  if (carousel) {
    var slides = Array.prototype.slice.call(carousel.querySelectorAll(".carousel-slide"));
    var indicators = Array.prototype.slice.call(carousel.querySelectorAll("[data-carousel-index]"));
    var activeSlide = 0;
    var carouselTimer;
    var showSlide = function (index) {
      activeSlide = (index + slides.length) % slides.length;
      slides.forEach(function (slide, i) {
        slide.classList.toggle("is-active", i === activeSlide);
        slide.setAttribute("aria-hidden", String(i !== activeSlide));
      });
      indicators.forEach(function (button, i) {
        button.setAttribute("aria-pressed", String(i === activeSlide));
      });
    };
    var stopCarousel = function () {
      window.clearInterval(carouselTimer);
      carouselTimer = null;
    };
    var startCarousel = function () {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
          document.hidden || carouselTimer) { return; }
      carouselTimer = window.setInterval(function () {
        showSlide(activeSlide + 1);
      }, 6000);
    };
    indicators.forEach(function (button) {
      button.addEventListener("click", function () {
        showSlide(Number(button.getAttribute("data-carousel-index")));
      });
    });
    carousel.addEventListener("mouseenter", stopCarousel);
    carousel.addEventListener("mouseleave", startCarousel);
    carousel.addEventListener("focusin", stopCarousel);
    carousel.addEventListener("focusout", function (event) {
      if (!carousel.contains(event.relatedTarget)) { startCarousel(); }
    });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) { stopCarousel(); }
      else { startCarousel(); }
    });
    startCarousel();
  }

  function setDrawer(open) {
    if (!sidebar || !toggle) { return; }
    body.classList.toggle("nav-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    if (main) { main.inert = open; }
    if (open) {
      var first = sidebar.querySelector(".nav-link, button");
      if (first) { first.focus(); }
    }
  }
  if (toggle && sidebar) {
    toggle.addEventListener("click", function () { setDrawer(!body.classList.contains("nav-open")); });
    if (scrim) { scrim.addEventListener("click", function () { setDrawer(false); toggle.focus(); }); }
    document.addEventListener("keydown", function (event) {
      if (!body.classList.contains("nav-open")) { return; }
      if (event.key === "Escape") { setDrawer(false); toggle.focus(); return; }
      if (event.key === "Tab") {            // keep keyboard focus inside the open drawer
        var items = sidebar.querySelectorAll("a[href], button");
        var firstItem = items[0], lastItem = items[items.length - 1];
        if (event.shiftKey && document.activeElement === firstItem) { event.preventDefault(); lastItem.focus(); }
        else if (!event.shiftKey && document.activeElement === lastItem) { event.preventDefault(); firstItem.focus(); }
      }
    });
    var onResize = function () { if (desktop.matches) { setDrawer(false); } };
    if (desktop.addEventListener) { desktop.addEventListener("change", onResize); }
    sidebar.addEventListener("click", function (event) {
      if (event.target.closest && event.target.closest("a.nav-link")) { setDrawer(false); }
    });
  }

  // ---- Responsive tables ---------------------------------------------
  // On small screens each row becomes a card. Copy every column heading into
  // data-label so the CSS can print it beside the value.
  document.querySelectorAll("table.table").forEach(function (table) {
    var headRow = table.querySelector("thead tr");
    if (!headRow) { return; }
    var labels = Array.prototype.map.call(headRow.children, function (th) {
      return th.querySelector(".sr-only") ? "" : th.textContent.trim();
    });
    table.querySelectorAll("tbody tr").forEach(function (row) {
      Array.prototype.forEach.call(row.children, function (cell, index) {
        if (labels[index]) { cell.setAttribute("data-label", labels[index]); }
      });
    });
    table.classList.add("is-stackable");
  });

  // ---- Stop double submits: disable the button once a form is sent -----
  document.querySelectorAll("form[method='post']").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("button[type='submit']");
      if (button) {
        window.setTimeout(function () {
          button.disabled = true;
          button.classList.add("is-loading");
        }, 0);
      }
    });
  });

  // ---- Print buttons (no inline scripts needed) ----------------------
  document.querySelectorAll("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  // ---- Claim form: show claimant details only for someone else -------
  var claimedBy = document.getElementById("f-claimed_by");
  var repFields = document.querySelector("[data-rep-fields]");
  if (claimedBy && repFields) {
    var toggleRep = function () { repFields.hidden = claimedBy.value === "self"; };
    claimedBy.addEventListener("change", toggleRep);
    toggleRep();
  }

  // ---- Schedule form: show monthly pension x months as the total -----
  var rate = document.getElementById("f-monthly_rate");
  var months = document.getElementById("f-months_covered");
  var preview = document.getElementById("amount-preview");
  if (rate && months && preview) {
    var showTotal = function () {
      var r = parseFloat(String(rate.value).replace(/,/g, ""));
      var m = parseInt(months.value, 10);
      if (r > 0 && m > 0) {
        preview.textContent = "Amount per beneficiary: \u20b1" + (r * m).toLocaleString("en-PH", {
          minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " (" + m + (m === 1 ? " month" : " months") + ")";
      }
    };
    rate.addEventListener("input", showTotal);
    months.addEventListener("change", showTotal);
    showTotal();
  }

  // ---- Move focus to the first error summary so screen readers read it
  var alertBox = document.querySelector(".main .alert-error[role='alert']");
  if (alertBox) { alertBox.setAttribute("tabindex", "-1"); alertBox.focus({ preventScroll: false }); }
})();
