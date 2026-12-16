document.addEventListener("DOMContentLoaded", function () {
    // Historical cutoff analysis on the College Details page
    const cutoffAnalysis = document.getElementById("historicalCutoffAnalysis");
    if (cutoffAnalysis) {
        const courseSelect = document.getElementById("historicalCourseSelect");
        const categoryMessage = document.getElementById("cutoffCategoryMessage");
        const categoryWrap = document.getElementById("cutoffCategoryChartWrap");
        let categoryChart = null;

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
                showCategoryMessage("Historical data not available for this course.");
                return;
            }

            categoryMessage.textContent = "Loading cutoff data...";
            categoryMessage.hidden = false;

            const url = new URL(cutoffAnalysis.dataset.cutoffsUrl, window.location.origin);
            url.searchParams.set("course", courseName);

            try {
                const response = await fetch(url, { headers: { Accept: "application/json" } });
                const data = await response.json();
                if (!response.ok) {
                    throw new Error(data.error || "Unable to load cutoff data.");
                }

                const categoryCutoffs = Array.isArray(data.category_cutoffs) ? data.category_cutoffs : [];
                if (!categoryCutoffs.length) {
                    showCategoryMessage("Historical data not available for this course.");
                } else if (!window.Chart) {
                    showCategoryMessage("The chart library could not be loaded. Please reload to try again.");
                } else {
                    if (categoryChart) categoryChart.destroy();
                    categoryMessage.hidden = true;
                    categoryWrap.hidden = false;
                    const chartStyles = getComputedStyle(document.documentElement);
                    const catCountLabel = `${categoryCutoffs.length} ${categoryCutoffs.length === 1 ? "category" : "categories"} recorded`;
                    categoryChart = new Chart(document.getElementById("cutoffCategoryChart"), {
                        type: "bar",
                        data: {
                            labels: categoryCutoffs.map((item) => item.category),
                            datasets: [{
                                label: "Actual cutoff rank (KEA UGCET-2025)",
                                data: categoryCutoffs.map((item) => item.cutoff_rank),
                                backgroundColor: chartStyles.getPropertyValue("--chart-primary-soft").trim(),
                                borderColor: chartStyles.getPropertyValue("--chart-primary").trim(),
                                borderWidth: 1,
                                borderRadius: 5,
                                maxBarThickness: 52,
                            }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            color: chartStyles.getPropertyValue("--text").trim(),
                            plugins: {
                                title: {
                                    display: true,
                                    text: `Actual cutoff ranks — ${courseName} (${catCountLabel})`,
                                    color: chartStyles.getPropertyValue("--text").trim(),
                                },
                                legend: {
                                    display: true,
                                    labels: { color: chartStyles.getPropertyValue("--text").trim() },
                                },
                                tooltip: {
                                    backgroundColor: chartStyles.getPropertyValue("--chart-tooltip-bg").trim(),
                                    titleColor: chartStyles.getPropertyValue("--text").trim(),
                                    bodyColor: chartStyles.getPropertyValue("--text").trim(),
                                    borderColor: chartStyles.getPropertyValue("--border").trim(),
                                    borderWidth: 1,
                                    callbacks: {
                                        title: (items) => `Category: ${items[0].label}`,
                                        label: (context) =>
                                            `Cutoff rank: ${context.parsed.y.toLocaleString()} · ${courseName} · KEA UGCET-2025`,
                                    },
                                },
                            },
                            scales: {
                                x: {
                                    ticks: { color: chartStyles.getPropertyValue("--text-muted").trim() },
                                    grid: { color: chartStyles.getPropertyValue("--border").trim() },
                                    title: {
                                        display: true,
                                        text: "Category",
                                        color: chartStyles.getPropertyValue("--text").trim(),
                                    },
                                },
                                y: {
                                    ticks: { color: chartStyles.getPropertyValue("--text-muted").trim() },
                                    grid: { color: chartStyles.getPropertyValue("--border").trim() },
                                    title: {
                                        display: true,
                                        text: "Cutoff rank",
                                        color: chartStyles.getPropertyValue("--text").trim(),
                                    },
                                },
                            },
                        },
                    });
                }
            } catch (error) {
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

    const documentChecklist = document.getElementById("documentChecklist");
    const checklistProgress = document.getElementById("documentChecklistProgress");
    const resetChecklist = document.getElementById("resetDocumentChecklist");
    if (documentChecklist && checklistProgress) {
        const documentCheckboxes = Array.from(
            documentChecklist.querySelectorAll('input[type="checkbox"]')
        );

        function updateChecklistProgress() {
            const completed = documentCheckboxes.filter((checkbox) => checkbox.checked).length;
            checklistProgress.textContent = `${completed} of ${documentCheckboxes.length} marked complete`;
        }

        documentChecklist.addEventListener("change", updateChecklistProgress);
        if (resetChecklist) {
            resetChecklist.addEventListener("click", function () {
                documentCheckboxes.forEach((checkbox) => {
                    checkbox.checked = false;
                });
                updateChecklistProgress();
            });
        }
        updateChecklistProgress();
    }

    const guidanceLinks = Array.from(document.querySelectorAll(".guidance-sidebar a[href^='#']"));
    if (guidanceLinks.length && "IntersectionObserver" in window) {
        const guidanceSections = guidanceLinks
            .map((link) => document.querySelector(link.getAttribute("href")))
            .filter(Boolean);
        const activeSections = new Set();
        const sectionObserver = new IntersectionObserver(
            (entries) => {
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        activeSections.add(entry.target.id);
                    } else {
                        activeSections.delete(entry.target.id);
                    }
                });
                const activeId = guidanceSections.find((section) => activeSections.has(section.id))?.id;
                guidanceLinks.forEach((link) => {
                    if (link.hash === `#${activeId}`) {
                        link.setAttribute("aria-current", "location");
                    } else {
                        link.removeAttribute("aria-current");
                    }
                });
            },
            { rootMargin: "-15% 0px -70% 0px" }
        );
        guidanceSections.forEach((section) => sectionObserver.observe(section));
    }

    // 3. Course-wise Fee Details (KEA 2026-27 Fee Structure inside #courseFeeDetails)
    const feeSection = document.getElementById("courseFeeDetails");
    if (feeSection) {
        const feeCourseSelect = document.getElementById("feeCourseSelect");
        const categorySelect = document.getElementById("feeCategorySelect");
        const incomeGroup = document.getElementById("keaFeeIncomeGroup");
        const incomeSelect = document.getElementById("keaFeeIncomeSelect");
        const quotaSelect = document.getElementById("feeQuotaSelect");
        const yearSelect = document.getElementById("feeAcademicYearSelect");
        const loadingMessage = document.getElementById("feeLoadingMessage");
        const statusMessage = document.getElementById("feeStatusMessage");
        let latestKeaRequest = 0;

        function syncIncomeControlLabels() {
            const cat = categorySelect ? categorySelect.value : "GM";
            const isIncomeCat = cat === "SC" || cat === "ST" || cat === "1G";
            if (incomeGroup) {
                incomeGroup.hidden = !isIncomeCat;
            }
            if (incomeSelect && isIncomeCat) {
                const limitText = cat === "1G" ? "₹2.5 Lakhs" : "₹10.00 Lakhs";
                incomeSelect.options[0].textContent = `Annual income up to ${limitText} (Eligible)`;
                incomeSelect.options[1].textContent = `Annual income above ${limitText} (General fee)`;
            }
        }

        async function refreshKeaFee() {
            const keaFeeUrl = feeSection.dataset.keaFeeUrl;
            if (!keaFeeUrl || !feeCourseSelect || !categorySelect) return;
            syncIncomeControlLabels();

            const url = new URL(keaFeeUrl, window.location.origin);
            url.searchParams.set("course", feeCourseSelect.value);
            url.searchParams.set("category", categorySelect.value || "GM");
            url.searchParams.set(
                "income_eligibility",
                incomeSelect && incomeGroup && !incomeGroup.hidden ? incomeSelect.value : "eligible"
            );
            url.searchParams.set("seat_type", quotaSelect ? quotaSelect.value : "regular");

            const requestId = ++latestKeaRequest;
            if (loadingMessage) loadingMessage.hidden = false;
            if (statusMessage) statusMessage.hidden = true;

            try {
                const resp = await fetch(url, { headers: { Accept: "application/json" } });
                const data = await resp.json();
                if (requestId !== latestKeaRequest) return;
                if (!resp.ok) {
                    if (statusMessage) {
                        statusMessage.textContent = data.error || "Unable to load fee details.";
                        statusMessage.classList.add("is-error");
                        statusMessage.hidden = false;
                    }
                    return;
                }

                const setText = (id, value) => {
                    const el = document.getElementById(id);
                    if (el) el.textContent = value;
                };
                setText("keaApplicableFee", data.applicable_fee_display);
                setText("keaCollegeType", data.college_type);
                setText("keaCourseName", data.course_name);
                setText("keaSelectedCategory", data.selected_category);
                setText("keaSnqFee", data.snq_fee_display);
                setText("keaUniversityFee", data.university_fee_display);
                setText("keaFeeSource", `${data.source_pdf} (Page ${data.source_page})`);
                setText("keaIncomeCondition", data.income_condition);
                setText("keaRuleExplanation", data.rule_explanation);

                const statusBadge = document.getElementById("keaVerificationStatus");
                if (statusBadge) {
                    statusBadge.textContent = data.status_label;
                    statusBadge.className =
                        data.verification_status === "verified" ? "badge badge-safe" : "badge badge-stretch";
                }

                const unverifiedNotice = document.getElementById("keaUnverifiedNotice");
                if (unverifiedNotice) {
                    if (data.verification_status === "verified") {
                        unverifiedNotice.hidden = true;
                    } else {
                        unverifiedNotice.replaceChildren();
                        const strong = document.createElement("strong");
                        strong.textContent = "College fee classification not verified: ";
                        unverifiedNotice.appendChild(strong);
                        unverifiedNotice.appendChild(document.createTextNode(data.rule_explanation || ""));
                        unverifiedNotice.hidden = false;
                    }
                }
            } catch (error) {
                if (requestId === latestKeaRequest && statusMessage) {
                    statusMessage.textContent = error.message || "Unable to load fee details.";
                    statusMessage.classList.add("is-error");
                    statusMessage.hidden = false;
                }
            } finally {
                if (requestId === latestKeaRequest && loadingMessage) {
                    loadingMessage.hidden = true;
                }
            }
        }

        syncIncomeControlLabels();
        if (feeCourseSelect) feeCourseSelect.addEventListener("change", refreshKeaFee);
        if (categorySelect) {
            categorySelect.addEventListener("change", () => {
                if (quotaSelect && categorySelect.value === "SNQ") {
                    quotaSelect.value = "snq";
                } else if (quotaSelect && quotaSelect.value === "snq") {
                    quotaSelect.value = "regular";
                }
                refreshKeaFee();
            });
        }
        if (incomeSelect) incomeSelect.addEventListener("change", refreshKeaFee);
        if (quotaSelect) quotaSelect.addEventListener("change", refreshKeaFee);
        if (yearSelect) yearSelect.addEventListener("change", refreshKeaFee);
    }
});
