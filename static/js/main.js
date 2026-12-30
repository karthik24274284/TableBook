/* TableBook front-end helpers (vanilla JS, no build step) */
(function () {
  "use strict";

  /* Show / hide password fields that have a toggle button. */
  document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var input = document.getElementById(button.getAttribute("data-password-toggle"));
      if (!input) return;
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.innerHTML = show ? '<i class="fa-regular fa-eye-slash"></i>' : '<i class="fa-regular fa-eye"></i>';
    });
  });

  /* Ask before submitting forms marked with data-confirm (cancel, reject, delete). */
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        event.preventDefault();
      }
    });
  });

  /* Booking widget on the restaurant detail page.
     The date change reloads the time-slot list from the availability API. */
  var widget = document.querySelector("[data-booking-widget]");
  if (!widget) return;

  var apiUrl = widget.getAttribute("data-api-url");
  var dateInput = widget.querySelector("#booking-date");
  var slotSelect = widget.querySelector("#booking-slot");
  var guestsSelect = widget.querySelector("#booking-guests");
  var submitBtn = widget.querySelector("#booking-check-btn");
  var statusBox = widget.querySelector("#booking-slot-status");

  function setStatus(text, isError) {
    if (!statusBox) return;
    statusBox.textContent = text || "";
    statusBox.className = "small mt-2 " + (isError ? "text-danger" : "text-muted-2");
  }

  function loadSlots() {
    var date = dateInput.value;
    if (!date) return;
    slotSelect.innerHTML = '<option value="">Loading...</option>';
    slotSelect.disabled = true;
    if (submitBtn) submitBtn.disabled = true;
    setStatus("", false);

    fetch(apiUrl + "?date=" + encodeURIComponent(date), {
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then(function (response) { return response.json(); })
      .then(function (data) {
        slotSelect.innerHTML = "";
        if (!data.ok || !data.slots || data.slots.length === 0) {
          slotSelect.innerHTML = '<option value="">No slots available</option>';
          setStatus(data.message || "No time slots are available on this date. Try another date.", true);
          return;
        }
        var placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = "Choose a time slot";
        slotSelect.appendChild(placeholder);
        data.slots.forEach(function (slot) {
          var option = document.createElement("option");
          option.value = slot.value;
          option.textContent = slot.label;
          slotSelect.appendChild(option);
        });
        slotSelect.disabled = false;
        if (guestsSelect) guestsSelect.disabled = false;
        if (submitBtn) submitBtn.disabled = false;
        if (data.message) setStatus(data.message, false);
      })
      .catch(function () {
        slotSelect.innerHTML = '<option value="">Could not load slots</option>';
        setStatus("Could not load time slots. Check your connection and try again.", true);
      });
  }

  if (dateInput) {
    dateInput.addEventListener("change", loadSlots);
  }
})();
