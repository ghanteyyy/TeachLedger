function editorForm() {
	return document.querySelector("[data-day-editor]");
}


function entryPanels() {
	const form = editorForm();
	return form ? [...form.querySelectorAll("[data-entry-panel]")].filter(panel => panel.dataset.deleted !== "true") : [];
}


function formatAmount(amount) {
	const currency = document.querySelector("#calendar-content").dataset.currency;

	return currency + " " + new Intl.NumberFormat("en", {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2,
	}).format(Number.isFinite(amount) ? amount : 0);
}


function updateTotals() {
	const form = editorForm();

	if (!form) {
		return;
	}

	for (const panel of entryPanels()) {
		const count = panel.querySelector('[name$="-periods"]').valueAsNumber;
		const rate = panel.querySelector('[name$="-period_rate"]').valueAsNumber;
		const amount = count * rate;

		panel.querySelector("output").value = formatAmount(amount);
	}
}


function showEntry(index, focus = false) {
	const form = editorForm();

	if (!form) {
		return;
	}

	const panels = entryPanels();
	const active = Math.max(0, Math.min(index, panels.length - 1));

	form.dataset.activeIndex = String(active);
	form.querySelectorAll("[data-entry-panel]").forEach(panel => {
		panel.hidden = true;
	});

	if (panels[active]) {
		panels[active].hidden = false;
	}

	form.querySelector("[data-entry-position]").textContent = panels.length ? "Entry " + (active + 1) + " of " + panels.length : "No entries";
	form.querySelector("[data-previous-entry]").disabled = active === 0;
	form.querySelector("[data-next-entry]").disabled = active >= panels.length - 1;

	if (focus && panels[active]) {
		panels[active].querySelector("select:not(:disabled), input:not([type=hidden]):not(:disabled)")?.focus();
	}
}


function initializeCalendar() {
	const form = editorForm();

	if (!form) {
		return;
	}

	form.querySelectorAll("[data-add-day-entry], [data-remove-day-entry], [data-day-navigation]").forEach(control => {
		control.hidden = false;
	});

	const invalid = form.querySelector('[aria-invalid="true"]') || form.querySelector("[data-entry-panel] .errorlist");
	const errorPanel = invalid?.closest("[data-entry-panel]");

	showEntry(errorPanel ? entryPanels().indexOf(errorPanel) : 0);
	updateTotals();
}


document.addEventListener("input", (event) => {
	if (event.target.closest("[data-day-editor]")) {
		updateTotals();
	}
});


document.addEventListener("change", (event) => {
	const panel = event.target.closest("[data-entry-panel]");

	if (!panel || !event.target.matches('select[name$="-college"], select[name$="-semester"]')) {
		return;
	}

	const college = panel.querySelector('[name$="-college"]').value;
	const semester = panel.querySelector('[name$="-semester"]').value;
	const catalog = JSON.parse(document.querySelector("#calendar-subjects").textContent);
	const subject = panel.querySelector('[name$="-subject"]');
	const options = catalog[college + ":" + semester] || [];
	const previous = subject.value;
	const placeholder = options.length ? "Select a subject" : "No subjects available";
	subject.replaceChildren(new Option(placeholder, ""), ...options.map(option => new Option(option.name, option.id)));
	if (options.some(option => option.id === previous)) {
		subject.value = previous;
	} else if (options.length === 1) {
		subject.value = options[0].id;
	}
	subject.required = options.length > 1;
	subject.dispatchEvent(new Event("change", { bubbles: true }));

	if (event.target.name.endsWith("-college")) {
		const rates = JSON.parse(document.querySelector("#calendar-rates").textContent);
		const rate = panel.querySelector('[name$="-period_rate"]');
		rate.value = rates[college] || "";
		rate.dispatchEvent(new Event("input", { bubbles: true }));
	}
});


document.addEventListener("click", (event) => {
	const form = editorForm();

	if (!form) {
		return;
	}

	if (event.target.closest("[data-previous-entry]")) {
		showEntry(Number(form.dataset.activeIndex) - 1, true);
	}

	if (event.target.closest("[data-next-entry]")) {
		showEntry(Number(form.dataset.activeIndex) + 1, true);
	}

	if (event.target.closest("[data-add-day-entry]")) {
		const total = form.querySelector('[name="day-TOTAL_FORMS"]');
		const limit = Number(form.querySelector('[name="day-MAX_NUM_FORMS"]').value);

		if (Number(total.value) >= limit) {
			return;
		}

		const template = form.querySelector("#empty-day-entry").innerHTML.replaceAll("__prefix__", total.value);

		form.querySelector("[data-entry-panels]").insertAdjacentHTML("beforeend", template);
		total.value = Number(total.value) + 1;
		form.querySelectorAll("[data-remove-day-entry]").forEach(button => {
			button.hidden = false;
		});

		showEntry(entryPanels().length - 1, true);
		updateTotals();
	}

	const remove = event.target.closest("[data-remove-day-entry]");

	if (remove) {
		const panel = remove.closest("[data-entry-panel]");
		panel.dataset.deleted = "true";
		panel.querySelectorAll("input, select").forEach(control => {
			control.disabled = true;
		});

		const deletion = panel.querySelector('[name$="-DELETE"]');
		deletion.disabled = false;
		deletion.value = "on";

		showEntry(Number(form.dataset.activeIndex), true);
		updateTotals();
	}
});

// Reveal the first invalid entry before shared form validation focuses its field.
let revealingError = false;
document.addEventListener("invalid", (event) => {
	const panel = event.target.closest("[data-entry-panel]");
	if (!panel || revealingError) {
		return;
	}

	revealingError = true;
	showEntry(entryPanels().indexOf(panel));
	const rateDetails = event.target.closest(".day-entry-rate");
	if (rateDetails) {
		rateDetails.open = true;
	}
	queueMicrotask(() => {
		revealingError = false;
	});
}, true);

document.addEventListener("submit", async (event) => {
	const form = event.target.closest("[data-day-editor]");
	if (!form) {
		return;
	}

	event.preventDefault();

	if (form.dataset.saving) {
		return;
	}

	if (!form.checkValidity()) {
		const invalid = form.querySelector("input:invalid, select:invalid");

		if (invalid) {
			showEntry(entryPanels().indexOf(invalid.closest("[data-entry-panel]")));
			invalid.focus();
		}

		return;
	}

	const payload = new FormData(form);
	const enabled = [...form.querySelectorAll("input, select, button")].filter(control => !control.disabled);

	form.dataset.saving = "true";
	enabled.forEach(control => {
		control.disabled = true;
	});

	const feedback = form.querySelector(".calendar-feedback");
	feedback.classList.remove("field-error");
	feedback.textContent = "Saving all classes…";

	try {
		const response = await fetch(form.action, {
			method: "POST",
			body: payload,
			credentials: "same-origin"
		});

		const html = new DOMParser().parseFromString(await response.text(), "text/html");
		const updated = html.querySelector("#calendar-content");

		if (!updated) {
			throw new Error("Your sign-in may have expired. Refresh the page and try again.");
		}

		if (!response.ok && response.status !== 422) {
			throw new Error("Classes could not be saved. Please try again.");
		}

		document.querySelector("#calendar-content").replaceWith(updated);
		initializeCalendar();
		updated.querySelector('[aria-invalid="true"]')?.focus();
	}

	catch (error) {
		feedback.classList.add("field-error");
		feedback.textContent = error.message || "Classes could not be saved. Please try again.";
	}

	finally {
		delete form.dataset.saving;

		enabled.forEach(control => {
			control.disabled = false;
		});
	}
});

initializeCalendar();
