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
                    categoryChart = new Chart(document.getElementById("cutoffCategoryChart"), {
                        type: "bar",
                        data: {
                            labels: categoryCutoffs.map((item) => item.category),
                            datasets: [{
                                label: "Actual cutoff rank (year not recorded)",
                                data: categoryCutoffs.map((item) => item.cutoff_rank),
                                backgroundColor: chartStyles.getPropertyValue("--chart-primary-soft").trim(),
                                borderColor: chartStyles.getPropertyValue("--chart-primary").trim(),
                                borderWidth: 1,
                                borderRadius: 5,
                            }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            color: chartStyles.getPropertyValue("--text").trim(),
                            plugins: {
                                title: {
                                    display: true,
                                    text: `Actual cutoff ranks — ${courseName}`,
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
                                            `Cutoff rank: ${context.parsed.y} · ${courseName} · year not recorded`,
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

    const feeSection = document.getElementById("courseFeeDetails");
    if (feeSection) {
        const feeCourseSelect = document.getElementById("feeCourseSelect");
        const categorySelect = document.getElementById("feeCategorySelect");
        const quotaSelect = document.getElementById("feeQuotaSelect");
        const yearSelect = document.getElementById("feeAcademicYearSelect");
        const categoryField = categorySelect.closest(".form-group");
        const quotaField = quotaSelect.closest(".form-group");
        const yearField = yearSelect.closest(".form-group");
        const loadingMessage = document.getElementById("feeLoadingMessage");
        const statusMessage = document.getElementById("feeStatusMessage");
        const recordCard = document.getElementById("feeRecordCard");
        const unverifiedSection = document.getElementById("unverifiedFeeSection");
        const unverifiedRecords = document.getElementById("unverifiedFeeRecords");
        let latestFeeRequest = 0;

        function setSelectOptions(select, values, placeholder, selectedValue) {
            select.replaceChildren();
            const placeholderOption = document.createElement("option");
            placeholderOption.value = "";
            placeholderOption.textContent = placeholder;
            select.appendChild(placeholderOption);

            values.forEach((value) => {
                const option = document.createElement("option");
                option.value = value;
                option.textContent = value === "ALL" ? "All categories (per source)" : value;
                select.appendChild(option);
            });

            select.value = values.includes(selectedValue) ? selectedValue : "";
            select.disabled = values.length === 0;
        }

        function formatFeeAmount(value) {
            if (value === null || value === undefined) {
                return "Fee information not available";
            }
            const amount = Number(value);
            if (!Number.isFinite(amount)) {
                return "Fee information not available";
            }
            return new Intl.NumberFormat("en-IN", {
                style: "currency",
                currency: "INR",
                maximumFractionDigits: 2,
            }).format(amount);
        }

        function setSourceLink(container, sourceUrl, label) {
            container.replaceChildren();
            if (!sourceUrl) {
                container.textContent = "Fee information not available";
                return;
            }

            let parsedUrl;
            try {
                parsedUrl = new URL(sourceUrl);
            } catch (error) {
                container.textContent = "Source URL not available";
                return;
            }
            if (parsedUrl.protocol !== "https:" && parsedUrl.protocol !== "http:") {
                container.textContent = "Source URL not available";
                return;
            }

            const link = document.createElement("a");
            link.href = parsedUrl.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = label;
            container.appendChild(link);
        }

        function renderVerifiedRecord(record) {
            if (!record) {
                recordCard.hidden = true;
                return;
            }

            document.getElementById("feeTuitionAmount").textContent =
                formatFeeAmount(record.tuition_fee);
            document.getElementById("feeOtherAmount").textContent =
                formatFeeAmount(record.other_fee);
            document.getElementById("feeTotalAmount").textContent =
                formatFeeAmount(record.total_fee);
            document.getElementById("feeAcademicYear").textContent =
                record.academic_year || "Fee information not available";
            document.getElementById("feeCategory").textContent =
                record.category === "ALL" ? "All categories (per source)" : record.category;
            document.getElementById("feeQuota").textContent =
                record.quota || "Fee information not available";
            document.getElementById("feeLastVerified").textContent =
                record.last_verified || "Fee information not available";
            const verificationBadge = document.getElementById("feeVerificationBadge");
            const isVerified = record.verification_status === "verified";
            const isProvisional = isVerified && record.source_status === "provisional";
            verificationBadge.textContent = !isVerified
                ? "Unverified"
                : isProvisional
                    ? "Verified source (provisional)"
                    : record.source_status === "final"
                        ? "Verified"
                        : "Verified source (status unspecified)";
            verificationBadge.className = !isVerified
                ? "badge badge-fee-unverified"
                : isProvisional
                    ? "badge badge-fee-provisional"
                    : "badge badge-fee-verified";
            const sourceStatusNote = document.getElementById("feeSourceStatusNote");
            sourceStatusNote.hidden = !isProvisional;
            sourceStatusNote.textContent =
                "This is the provisional total published in KEA's 2026-27 schedule. " +
                "The notice lists INR 10,590 in other fees and INR 12,320 in university fees as included; " +
                "it does not publish a complete tuition/other-fee breakdown for this record. " +
                "Check for later KEA updates before payment.";
            setSourceLink(
                document.getElementById("feeSource"),
                record.source_url,
                isProvisional
                    ? "Open official KEA provisional fee schedule"
                    : "Open official fee source"
            );
            recordCard.hidden = false;
        }

        function renderUnverifiedRecords(records) {
            unverifiedRecords.replaceChildren();
            if (!records.length) {
                unverifiedSection.hidden = true;
                return;
            }

            records.forEach((record) => {
                const card = document.createElement("article");
                card.className = "fee-unverified-card";
                const heading = document.createElement("h4");
                heading.textContent =
                    `${record.category} · ${record.quota} · ${record.academic_year} — Unverified`;
                card.appendChild(heading);

                const amounts = document.createElement("p");
                amounts.textContent =
                    `Tuition: ${formatFeeAmount(record.tuition_fee)} · ` +
                    `Other fees: ${formatFeeAmount(record.other_fee)} · ` +
                    "Total: not calculated (unverified)";
                card.appendChild(amounts);

                if (record.source_url) {
                    const source = document.createElement("p");
                    setSourceLink(source, record.source_url, "Source supplied (not verified)");
                    card.appendChild(source);
                }
                unverifiedRecords.appendChild(card);
            });
            unverifiedSection.hidden = false;
        }

        function showFeeStatus(message, isError) {
            statusMessage.textContent = message;
            statusMessage.classList.toggle("is-error", Boolean(isError));
            statusMessage.hidden = false;
        }

        async function loadFeeOptions(level) {
            const courseName = feeCourseSelect ? feeCourseSelect.value : "";
            const requestId = ++latestFeeRequest;
            if (!courseName) {
                categoryField.hidden = true;
                quotaField.hidden = true;
                yearField.hidden = true;
                loadingMessage.hidden = true;
                recordCard.hidden = true;
                unverifiedSection.hidden = true;
                showFeeStatus(
                    "Verified fee information is currently unavailable for this selection.",
                    false
                );
                return;
            }

            const category = categorySelect.value;
            const quota = quotaSelect.value;
            const academicYear = yearSelect.value;
            if (level === "course") {
                categoryField.hidden = true;
                quotaField.hidden = true;
                yearField.hidden = true;
            } else if (level === "category") {
                quotaField.hidden = true;
                yearField.hidden = true;
            } else if (level === "quota") {
                yearField.hidden = true;
            }
            const url = new URL(feeSection.dataset.feesUrl, window.location.origin);
            url.searchParams.set("course", courseName);
            if (level !== "course" && category) {
                url.searchParams.set("category", category);
            }
            if ((level === "quota" || level === "year") && quota) {
                url.searchParams.set("quota", quota);
            }
            if (level === "year" && academicYear) {
                url.searchParams.set("academic_year", academicYear);
            }

            loadingMessage.hidden = false;
            statusMessage.hidden = true;
            recordCard.hidden = true;
            unverifiedSection.hidden = true;

            try {
                const response = await fetch(url, {
                    headers: { Accept: "application/json" },
                });
                const data = await response.json();
                if (!response.ok) {
                    throw new Error(data.error || "Unable to load fee information.");
                }
                if (requestId !== latestFeeRequest) {
                    return;
                }

                const currentCategory = level === "course" ? "" : category;
                setSelectOptions(
                    categorySelect,
                    data.categories,
                    "Select category",
                    currentCategory
                );
                categoryField.hidden = data.categories.length === 0;
                const selectedCategory = categorySelect.value;

                const currentQuota = level === "course" || level === "category" ? "" : quota;
                setSelectOptions(
                    quotaSelect,
                    data.quotas,
                    "Select quota",
                    currentQuota
                );
                quotaField.hidden = !selectedCategory || data.quotas.length === 0;
                quotaSelect.disabled = !selectedCategory || data.quotas.length === 0;
                const selectedQuota = quotaSelect.value;

                const currentYear =
                    level === "course" || level === "category" || level === "quota"
                        ? ""
                        : academicYear;
                setSelectOptions(
                    yearSelect,
                    data.academic_years,
                    "Select academic year",
                    currentYear
                );
                yearField.hidden = !selectedQuota || data.academic_years.length === 0;
                yearSelect.disabled = !selectedQuota || data.academic_years.length === 0;

                renderUnverifiedRecords(data.unverified_records);

                const selectedRecord =
                    selectedCategory && selectedQuota && yearSelect.value
                        ? data.records.find(
                              (record) =>
                                  record.category === selectedCategory &&
                                  record.quota === selectedQuota &&
                                  record.academic_year === yearSelect.value
                          )
                        : null;
                renderVerifiedRecord(selectedRecord || null);

                if (selectedRecord) {
                    statusMessage.hidden = true;
                } else if (data.categories.length === 0) {
                    showFeeStatus(
                        "Verified fee information is currently unavailable for this selection.",
                        false
                    );
                } else if (!selectedCategory) {
                    showFeeStatus(
                        "Select an admission category supported by verified records.",
                        false
                    );
                } else if (!selectedQuota) {
                    showFeeStatus(
                        data.quotas.length
                            ? "Select a verified admission quota."
                            : "Verified fee information is currently unavailable for this selection.",
                        false
                    );
                } else if (!yearSelect.value) {
                    showFeeStatus(
                        data.academic_years.length
                            ? "Select an academic year with a verified fee record."
                            : "Verified fee information is currently unavailable for this selection.",
                        false
                    );
                } else {
                    showFeeStatus(
                        "Verified fee information is currently unavailable for this selection.",
                        false
                    );
                }
            } catch (error) {
                if (requestId === latestFeeRequest) {
                    console.error("Unable to load college fee information:", error);
                    renderVerifiedRecord(null);
                    renderUnverifiedRecords([]);
                    showFeeStatus(
                        error.message || "Unable to load fee information. Please try again.",
                        true
                    );
                }
            } finally {
                if (requestId === latestFeeRequest) {
                    loadingMessage.hidden = true;
                }
            }
        }

        if (feeCourseSelect) {
            feeCourseSelect.addEventListener("change", () => loadFeeOptions("course"));
            if (feeCourseSelect.value) {
                loadFeeOptions("course");
            }
        }
        categorySelect.addEventListener("change", () => loadFeeOptions("category"));
        quotaSelect.addEventListener("change", () => loadFeeOptions("quota"));
        yearSelect.addEventListener("change", () => loadFeeOptions("year"));
    }
});
