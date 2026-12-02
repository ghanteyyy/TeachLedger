const filters = document.querySelector(".timetable-filters");
filters?.addEventListener("change", () => filters.requestSubmit());

const subjectData = document.getElementById("timetable-subjects");

if (subjectData) {
  const subjects = JSON.parse(subjectData.textContent);
  const college = document.getElementById("id_college");
  const year = document.getElementById("id_academic_year");
  const semester = document.getElementById("id_semester");
  const subject = document.getElementById("id_subject");

  function updateSubjects() {
    const selected = subject.value;
    const options = subjects[`${college.value}:${year.value.trim()}:${semester.value}`] || [];
    const placeholder = options.length ? "Select a subject" : "No subjects for this term";
    subject.replaceChildren(new Option(placeholder, ""));
    for (const option of options) {
      subject.add(new Option(option.name, option.id));
    }
    if (options.some(option => String(option.id) === selected)) {
      subject.value = selected;
    } else if (options.length === 1) {
      subject.value = options[0].id;
    }
    subject.disabled = options.length === 0;
  }

  for (const field of [college, semester]) {
    field.addEventListener("change", updateSubjects);
  }
  year.addEventListener("input", updateSubjects);
  updateSubjects();
}
