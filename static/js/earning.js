const entryForm = document.querySelector("[data-earning-form]");
const rates = JSON.parse(document.querySelector("#college-rates").textContent);
const college = entryForm.elements.college;
const newCollege = entryForm.elements.new_college;
const periods = entryForm.elements.periods;
const rate = entryForm.elements.period_rate;
const basis = entryForm.elements.basis;
const title = entryForm.elements.title;
const result = entryForm.querySelector("[data-entry-total]");
const formatter = new Intl.NumberFormat("en", {
	minimumFractionDigits: 2,
	maximumFractionDigits: 2
});

function updateTotal() {
	const amount = periods.valueAsNumber * rate.valueAsNumber;
	result.value = entryForm.dataset.currency + " " + formatter.format(Number.isFinite(amount) ? amount : 0);
}

function updateCollege() {
	const adding = college.value === "";
	newCollege.closest("[data-new-college]").hidden = !adding;
	newCollege.required = adding;
}

function defaultRate() {
	return rates[college.value]?.[basis.value] || "";
}

college.addEventListener("change", () => {
	updateCollege();

	if (college.value) {
		rate.value = defaultRate();
	}

	updateTotal();
});

periods.addEventListener("input", updateTotal);
rate.addEventListener("input", updateTotal);


function updateBasis() {
	const project = basis.value === "project";

	entryForm.querySelector('label[for="id_periods"]').textContent = project ? "Number of projects" : "Number of periods";
	entryForm.querySelector('label[for="id_period_rate"]').textContent = project ? "Rate per project" : "Rate per period";
	title.required = project;
}

basis.addEventListener("change", () => {
	updateBasis();

	rate.value = defaultRate();
	rate.dispatchEvent(new Event("input", {
		bubbles: true
	}));

	updateTotal();
});


if (entryForm.dataset.newEntry === "true" && !rate.value) {
	rate.value = defaultRate();
}
updateCollege();
updateBasis();
updateTotal();

result.parentElement.hidden = false;
