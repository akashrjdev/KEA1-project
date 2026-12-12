document.addEventListener("DOMContentLoaded", function () {
    const themeOptions = Array.from(document.querySelectorAll("[data-theme-option]"));

    function setTheme(theme, persist) {
        const selectedTheme = theme === "dark" ? "dark" : "light";
        document.documentElement.dataset.theme = selectedTheme;
        themeOptions.forEach((option) => {
            option.setAttribute("aria-pressed", String(option.dataset.themeOption === selectedTheme));
        });

        if (persist) {
            try {
                localStorage.setItem("kcet-theme", selectedTheme);
            } catch (error) {
                // Keep the active theme usable when browser storage is unavailable.
            }
        }

        window.dispatchEvent(new CustomEvent("kcet-theme-change", { detail: selectedTheme }));
    }

    themeOptions.forEach((option) => {
        option.addEventListener("click", () => setTheme(option.dataset.themeOption, true));
    });
    setTheme(document.documentElement.dataset.theme, false);

    // Historical cutoff analysis on the College Details page
    const cutoffAnalysis = document.getElementById("historicalCutoffAnalysis");
    if (cutoffAnalysis) {
        const courseSelect = document.getElementById("historicalCourseSelect");
        const yearsMessage = document.getElementById("historicalYears");
        const trendMessage = document.getElementById("cutoffTrendMessage");
        const categoryMessage = document.getElementById("cutoffCategoryMessage");
        const trendWrap = document.getElementById("cutoffTrendChartWrap");
        const categoryWrap = document.getElementById("cutoffCategoryChartWrap");
        let trendChart = null;
        let categoryChart = null;

        function updateChartTheme() {
            const styles = getComputedStyle(document.documentElement);
            const text = styles.getPropertyValue("--text").trim();
            const muted = styles.getPropertyValue("--text-muted").trim();
            const border = styles.getPropertyValue("--border").trim();
            const surface = styles.getPropertyValue("--surface").trim();

            [trendChart, categoryChart].forEach((chart) => {
                if (!chart) return;
                chart.options.color = text;
                if (chart.options.plugins.title) {
                    chart.options.plugins.title.color = text;
                }
                if (chart.options.plugins.legend) {
                    chart.options.plugins.legend.labels.color = text;
                }
                if (chart.options.plugins.tooltip) {
                    chart.options.plugins.tooltip.backgroundColor = surface;
                    chart.options.plugins.tooltip.titleColor = text;
                    chart.options.plugins.tooltip.bodyColor = text;
                    chart.options.plugins.tooltip.borderColor = border;
                    chart.options.plugins.tooltip.borderWidth = 1;
                }
                ["x", "y"].forEach((axis) => {
                    if (!chart.options.scales[axis]) return;
                    chart.options.scales[axis].ticks.color = muted;
                    chart.options.scales[axis].grid.color = border;
                    chart.options.scales[axis].title.color = text;
                });
                chart.update("none");
            });
        }

        window.addEventListener("kcet-theme-change", updateChartTheme);

        function showTrendMessage(message) {
            if (trendChart) {
                trendChart.destroy();
                trendChart = null;
            }
            trendWrap.hidden = true;
            trendMessage.textContent = message;
            trendMessage.hidden = false;
        }

        function showCategoryMessage(message) {
            if (categoryChart) {
                categoryChart.destroy();
                categoryChart = null;
            }
            categoryWrap.hidden = true;
            categoryMessage.textContent = message;
            categoryMessage.hidden = false;
        }

        async function loadCutoffAnalysis() {
            const courseName = courseSelect ? courseSelect.value : "";
            if (!courseName) {
                yearsMessage.textContent = "Available historical years: none recorded.";
                showTrendMessage("Historical data not available for a year-by-year trend.");
                showCategoryMessage("Historical data not available for this course.");
                return;
            }

            trendMessage.textContent = "Loading cutoff data...";
            trendMessage.hidden = false;
            categoryMessage.textContent = "Loading cutoff data...";
            categoryMessage.hidden = false;
            yearsMessage.textContent = "Checking available historical years...";

            const url = new URL(cutoffAnalysis.dataset.cutoffsUrl, window.location.origin);
            url.searchParams.set("course", courseName);

            try {
                const response = await fetch(url, { headers: { Accept: "application/json" } });
                const data = await response.json();
                if (!response.ok) {
                    throw new Error(data.error || "Unable to load cutoff data.");
                }

                const availableYears = Array.isArray(data.available_years) ? data.available_years : [];
                yearsMessage.textContent = availableYears.length
                    ? `Available historical years: ${availableYears.join(", ")}`
                    : "Available historical years: none recorded in the source dataset.";

                const yearlyCutoffs = Array.isArray(data.yearly_cutoffs) ? data.yearly_cutoffs : [];
                if (yearlyCutoffs.length && window.Chart) {
                    if (trendChart) trendChart.destroy();
                    trendMessage.hidden = true;
                    trendWrap.hidden = false;
                    const categories = [...new Set(yearlyCutoffs.map((item) => item.category))];
                    trendChart = new Chart(document.getElementById("cutoffTrendChart"), {
                        type: "line",
                        data: {
                            labels: availableYears,
                            datasets: categories.map((category, index) => ({
                                label: category,
                                data: availableYears.map((year) => {
                                    const row = yearlyCutoffs.find(
                                        (item) => item.year === year && item.category === category
                                    );
                                    return row ? row.cutoff_rank : null;
                                }),
                                borderColor: `hsl(${index * 47 + 210}, 68%, 48%)`,
                                backgroundColor: `hsla(${index * 47 + 210}, 68%, 48%, 0.14)`,
                                spanGaps: false,
                                tension: 0.25,
                            })),
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                title: { display: true, text: `Yearly cutoff ranks — ${courseName}` },
                                tooltip: {
                                    callbacks: {
                                        title: (items) => `Year: ${items[0].label}`,
                                        label: (context) =>
                                            `${courseName} · ${context.dataset.label}: ${context.parsed.y}`,
                                    },
                                },
                            },
                            scales: {
                                x: { title: { display: true, text: "Year" } },
                                y: { title: { display: true, text: "Cutoff rank" } },
                            },
                        },
                    });
                    updateChartTheme();
                } else {
                    showTrendMessage(
                        "Historical data not available for a year-by-year trend; the source dataset does not record cutoff years."
                    );
                }

                const categoryCutoffs = Array.isArray(data.category_cutoffs) ? data.category_cutoffs : [];
                if (!categoryCutoffs.length) {
                    showCategoryMessage("Historical data not available for this course.");
                } else if (!window.Chart) {
                    showCategoryMessage("The chart library could not be loaded. Please reload to try again.");
                } else {
                    if (categoryChart) categoryChart.destroy();
                    categoryCutoffs.sort(
                        (a, b) => a.cutoff_rank - b.cutoff_rank || a.category.localeCompare(b.category)
                    );
                    categoryMessage.hidden = true;
                    categoryWrap.hidden = false;
                    categoryWrap.style.height = `${Math.max(320, categoryCutoffs.length * 30 + 100)}px`;
                    categoryChart = new Chart(document.getElementById("cutoffCategoryChart"), {
                        type: "bar",
                        data: {
                            labels: categoryCutoffs.map((item) => item.category),
                            datasets: [{
                                label: "Actual cutoff rank (year not recorded)",
                                data: categoryCutoffs.map((item) => item.cutoff_rank),
                                backgroundColor: "rgba(45, 99, 210, 0.72)",
                                borderColor: "rgb(45, 99, 210)",
                                borderWidth: 1,
                                borderRadius: 5,
                                maxBarThickness: 20,
                            }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            indexAxis: "y",
                            plugins: {
                                title: { display: true, text: `Actual cutoff ranks — ${courseName}` },
                                legend: { display: true },
                                tooltip: {
                                    callbacks: {
                                        title: (items) => `Category: ${items[0].label}`,
                                        label: (context) =>
                                            `Cutoff rank: ${context.parsed.y} · ${courseName} · year not recorded`,
                                    },
                                },
                            },
                            scales: {
                                x: {
                                    beginAtZero: true,
                                    title: {
                                        display: true,
                                        text: "Cutoff rank (lower is more competitive)",
                                    },
                                },
                                y: {
                                    reverse: true,
                                    title: { display: true, text: "Category" },
                                },
                            },
                        },
                    });
                    updateChartTheme();
                }
            } catch (error) {
                yearsMessage.textContent = "Historical cutoff data could not be loaded.";
                showTrendMessage(error.message || "Unable to load historical cutoff data.");
                showCategoryMessage(error.message || "Unable to load historical cutoff data.");
            }
        }

        if (courseSelect) {
            courseSelect.addEventListener("change", loadCutoffAnalysis);
        }
        loadCutoffAnalysis();
    }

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
