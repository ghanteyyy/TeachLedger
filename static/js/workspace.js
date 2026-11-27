const mobileToggle = document.querySelector(".mobile-toggle");
const workspace = document.querySelector(".workspace");

if (mobileToggle && workspace) {
	mobileToggle.hidden = false;
	workspace.classList.add("has-mobile-nav");

	const closeNav = () => {
		workspace.classList.remove("nav-open");
		mobileToggle.setAttribute("aria-expanded", "false");
	};

	mobileToggle.addEventListener("click", () => {
		const expanded = workspace.classList.toggle("nav-open");
		mobileToggle.setAttribute("aria-expanded", String(expanded));
	});

	document.addEventListener("keydown", (event) => {
		if (event.key === "Escape" && workspace.classList.contains("nav-open")) {
			closeNav();
			mobileToggle.focus();
		}
	});

	document.addEventListener("click", (event) => {
		if (!event.target.closest("#sidebar, .mobile-toggle")) {
			closeNav()
		};
	});
}
