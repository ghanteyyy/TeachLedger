for (const toggle of document.querySelectorAll("[data-password-toggle]")) {
	const input = toggle.parentElement.querySelector("input");
	toggle.hidden = false;

	toggle.addEventListener("click", () => {
		const visible = input.type === "password";
		input.type = visible ? "text" : "password";
		toggle.setAttribute("aria-pressed", String(visible));
		toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
	});
}
