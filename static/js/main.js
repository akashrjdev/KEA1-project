document.addEventListener("DOMContentLoaded", function () {
    // 1. Course quick-filter on Home Page
    const courseFilter = document.getElementById("course_filter");
    const courseSelect = document.getElementById("course_name");
    if (courseFilter && courseSelect) {
        const allOptions = Array.from(courseSelect.options).map((opt) => ({
            value: opt.value,
            text: opt.text,
            disabled: opt.disabled,
        }));

        courseFilter.addEventListener("input", function () {
            const term = this.value.trim().toLowerCase();
            const currentVal = courseSelect.value;
            courseSelect.innerHTML = "";

            let matchCount = 0;
            allOptions.forEach((item) => {
                if (item.disabled || !term || item.text.toLowerCase().includes(term)) {
                    const opt = document.createElement("option");
                    opt.value = item.value;
                    opt.text = item.text;
                    opt.disabled = item.disabled;
                    if (item.value === currentVal) {
                        opt.selected = true;
                    }
                    courseSelect.appendChild(opt);
                    if (!item.disabled) matchCount += 1;
                }
            });

            if (matchCount === 1) {
                const onlyOption = Array.from(courseSelect.options).find((o) => !o.disabled);
                if (onlyOption) onlyOption.selected = true;
            } else if (!courseSelect.value) {
                const placeholder = courseSelect.options[0];
                if (placeholder) placeholder.selected = true;
            }
        });
    }

    // 2. Results Page live filtering and sorting
    const searchInput = document.getElementById("resultSearch");
    const districtFilter = document.getElementById("districtFilter");
    const collegeTypeFilter = document.getElementById("collegeTypeFilter");
    const chanceFilter = document.getElementById("chanceFilter");
    const sortSelect = document.getElementById("sortSelect");
    const suitableCountEl = document.getElementById("suitableCount");
    const headingCountEl = document.getElementById("headingCount");
    const resultsTableWrap = document.getElementById("resultsTableWrap");
    const noFilterResults = document.getElementById("noFilterResults");
    const resetFiltersBtn = document.getElementById("resetFiltersBtn");
    const tables = [document.getElementById("eligibleTable")].filter(Boolean);

    if (tables.length > 0 && (searchInput || districtFilter || collegeTypeFilter || chanceFilter || sortSelect)) {
        const chanceOrder = { Safe: 0, Likely: 1 };

        function matchesSearch(searchBlob, rawQuery) {
            const qRaw = (rawQuery || "").trim().toLowerCase().replace(/\s+/g, " ");
            if (!qRaw) return true;
            if (searchBlob.includes(qRaw)) return true;
            const qClean = qRaw.replace(/[.,()/\\-]+/g, " ").replace(/\s+/g, " ").trim();
            if (qClean && searchBlob.includes(qClean)) return true;
            const tokens = qClean ? qClean.split(" ") : qRaw.split(" ");
            return tokens.length > 1 && tokens.every((tok) => searchBlob.includes(tok));
        }

        function applyFiltersAndSort() {
            const q = searchInput ? searchInput.value : "";
            const dist = districtFilter ? districtFilter.value.trim().toLowerCase() : "";
            const ctype = collegeTypeFilter ? collegeTypeFilter.value.trim().toLowerCase() : "";
            const chance = chanceFilter ? chanceFilter.value.trim().toLowerCase() : "";
            const sortBy = sortSelect ? sortSelect.value : "status_asc";

            let totalVisible = 0;
            let totalRows = 0;

            tables.forEach((table) => {
                const tbody = table.querySelector("tbody");
                if (!tbody) return;
                const rows = Array.from(tbody.querySelectorAll("tr.result-row"));
                totalRows += rows.length;

                rows.forEach((row) => {
                    const rowSearch = (row.dataset.search || "").toLowerCase();
                    const rowDist = (row.dataset.district || "").trim().toLowerCase();
                    const rowType = (row.dataset.collegeType || "").trim().toLowerCase();
                    const rowChance = (row.dataset.chance || "").trim().toLowerCase();

                    const textMatch = matchesSearch(rowSearch, q);
                    const distMatch = !dist || rowDist === dist;
                    const typeMatch = !ctype || rowType === ctype;
                    const chanceMatch = !chance || rowChance === chance;
                    const isVisible = textMatch && distMatch && typeMatch && chanceMatch;

                    row.style.display = isVisible ? "" : "none";
                    if (isVisible) totalVisible += 1;
                });

                rows.sort((a, b) => {
                    const codeA = a.dataset.code || "";
                    const codeB = b.dataset.code || "";
                    if (sortBy === "actual_asc") {
                        const diff = parseFloat(a.dataset.actual) - parseFloat(b.dataset.actual);
                        if (diff !== 0) return diff;
                        const predDiff = parseFloat(a.dataset.pred) - parseFloat(b.dataset.pred);
                        return predDiff !== 0 ? predDiff : codeA.localeCompare(codeB);
                    }
                    if (sortBy === "code_asc") {
                        return codeA.localeCompare(codeB);
                    }
                    if (sortBy === "pred_asc") {
                        const diff = parseFloat(a.dataset.pred) - parseFloat(b.dataset.pred);
                        return diff !== 0 ? diff : codeA.localeCompare(codeB);
                    }
                    const ca = chanceOrder[a.dataset.chance] ?? 2;
                    const cb = chanceOrder[b.dataset.chance] ?? 2;
                    if (ca !== cb) return ca - cb;
                    const predDiff = parseFloat(a.dataset.pred) - parseFloat(b.dataset.pred);
                    return predDiff !== 0 ? predDiff : codeA.localeCompare(codeB);
                });

                rows.forEach((row) => tbody.appendChild(row));
            });

            if (suitableCountEl) suitableCountEl.textContent = String(totalVisible);
            if (headingCountEl) headingCountEl.textContent = String(totalVisible);
            if (resultsTableWrap) resultsTableWrap.hidden = totalRows === 0 || totalVisible === 0;
            if (noFilterResults) noFilterResults.hidden = totalVisible > 0;
        }

        [searchInput, districtFilter, collegeTypeFilter, chanceFilter, sortSelect].forEach((el) => {
            if (el) {
                el.addEventListener("input", applyFiltersAndSort);
                el.addEventListener("change", applyFiltersAndSort);
            }
        });

        if (resetFiltersBtn) {
            resetFiltersBtn.addEventListener("click", () => {
                if (searchInput) searchInput.value = "";
                if (districtFilter) districtFilter.value = "";
                if (collegeTypeFilter) collegeTypeFilter.value = "";
                if (chanceFilter) chanceFilter.value = "";
                if (sortSelect) sortSelect.value = "status_asc";
                applyFiltersAndSort();
            });
        }

        if (
            (searchInput && searchInput.value) ||
            (districtFilter && districtFilter.value) ||
            (collegeTypeFilter && collegeTypeFilter.value) ||
            (chanceFilter && chanceFilter.value) ||
            (sortSelect && sortSelect.value !== "status_asc")
        ) {
            applyFiltersAndSort();
        }
    }
});
