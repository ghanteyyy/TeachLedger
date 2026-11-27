const fieldErrors = new WeakMap();
const pendingFocus = new WeakSet();

function messageFor(control) {
	const validity = control.validity;
	if (validity.valueMissing) {
		const label = control.labels?.[0]?.textContent.trim();
		return label ? `${label} is required.` : "Complete this field.";
	}

	if (validity.typeMismatch && control.type === "email") {
		return "Enter a valid email address.";}

	if (validity.badInput) {
		return "Enter a valid number.";}

	if (validity.rangeUnderflow) {
		return `Enter a value of at least ${control.min}.`;}

	if (validity.rangeOverflow) {
		return `Enter a value no greater than ${control.max}.`;}

	if (validity.tooShort) {
		return `Enter at least ${control.minLength} characters.`;}

	if (validity.tooLong) {
		return `Enter no more than ${control.maxLength} characters.`;}

	if (validity.stepMismatch) {
		return control.step === "" || control.step === "1" ? "Enter a whole number." : "Enter a value using the allowed increments.";
	}

	return "Check the format of this field and try again.";
}

document.addEventListener("invalid", (event) => {
	const control = event.target;
	const field = control.closest(".field");

	if (!field || !control.id || !control.form) {
		return;
	}

	event.preventDefault();

	let state = fieldErrors.get(control);

	if (!state) {
		const message = document.createElement("p");

		message.className = "field-error";
		message.id = `${control.id}_client_error`;
		message.setAttribute("role", "alert");

		const descriptions = control.getAttribute("aria-describedby");

		state = {
			message,
			descriptions,
			previousInvalid: control.getAttribute("aria-invalid")
		};

		fieldErrors.set(control, state);
		field.append(message);

		control.setAttribute("aria-describedby", [descriptions, message.id].filter(Boolean).join(" "));
		control.setAttribute("aria-invalid", "true");
	}

	state.message.textContent = messageFor(control);

	const form = control.form;

	if (!pendingFocus.has(form)) {
		pendingFocus.add(form);

		requestAnimationFrame(() => {
			pendingFocus.delete(form);
			control.focus();
		});
	}
}, true);

function clearError(event) {
	const control = event.target;
	const state = fieldErrors.get(control);

	if (!state || !control.validity.valid) {
		return;
	}

	state.message.remove();

	if (state.descriptions === null) {
		control.removeAttribute("aria-describedby");
	}

	else {
		control.setAttribute("aria-describedby", state.descriptions);
	}

	if (state.previousInvalid === null) {
		control.removeAttribute("aria-invalid");
	}

	else {
		control.setAttribute("aria-invalid", state.previousInvalid);
	}

	fieldErrors.delete(control);
}

document.addEventListener("input", clearError);
document.addEventListener("change", clearError);

document.addEventListener("submit", (event) => {
	const form = event.target;

	if (form.noValidate && !form.checkValidity()) {
		event.preventDefault();
	}
});
