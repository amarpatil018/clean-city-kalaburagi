document.addEventListener("DOMContentLoaded", function () {

    const mapElement = document.getElementById("complaint-map");
    const dataElement = document.getElementById("complaints-data");

    if (
        !mapElement ||
        !dataElement ||
        typeof L === "undefined"
    ) {
        return;
    }

    // Read complaint information supplied by Flask.
    let complaints = [];

    try {
        complaints = JSON.parse(
            dataElement.textContent || "[]"
        );
    } catch (error) {
        console.error(
            "Complaint data could not be read.",
            error
        );
    }

    // Kalaburagi map centre.
    const center = [17.3297, 76.8343];

    const map = L.map(mapElement).setView(center, 12);

    L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            maxZoom: 19,
            attribution: "© OpenStreetMap contributors"
        }
    ).addTo(map);

    const markerLayer = L.layerGroup().addTo(map);

    const categoryFilter =
        document.getElementById("categoryFilter");

    const statusFilter =
        document.getElementById("statusFilter");

    const searchInput =
        document.getElementById("searchInput");

    const tableStatus =
        document.getElementById("tableStatus");

    const refreshButton =
        document.getElementById("refreshBtn");

    const resultCount =
        document.getElementById("resultCount");

    // Marker colours based on complaint status.
    const colors = {
        "Pending": "#d97706",
        "In Progress": "#2563eb",
        "Resolved": "#16845b"
    };


    // Convert stored latitude,longitude into map coordinates.
    function getCoordinates(value) {

        if (typeof value !== "string") {
            return null;
        }

        const parts = value
            .split(",")
            .map(function (item) {
                return Number(item.trim());
            });

        if (
            parts.length !== 2 ||
            !Number.isFinite(parts[0]) ||
            !Number.isFinite(parts[1]) ||
            Math.abs(parts[0]) > 90 ||
            Math.abs(parts[1]) > 180
        ) {
            return null;
        }

        return parts;
    }


    // Safely create text elements for map popups.
    function addText(parent, tag, value) {

        const element = document.createElement(tag);

        element.textContent = value || "";

        parent.appendChild(element);

        return element;
    }


    // Highlight and scroll to a matching complaint row when its map marker is clicked.
    function focusComplaintRow(complaintId) {

        const rows = document.querySelectorAll("#complaintRows tr[data-id]");
        rows.forEach(function (r) {
            r.classList.remove("is-highlighted");
        });

        const targetRow = Array.from(rows).find(function (row) {
            return String(row.dataset.complaintId || "") === String(complaintId);
        });

        if (!targetRow) {
            return;
        }

        targetRow.hidden = false;
        targetRow.classList.add("is-highlighted");
        targetRow.scrollIntoView({
            behavior: "smooth",
            block: "center"
        });
    }


    // Draw complaint markers on the map.
    function renderMarkers(fitMap = false) {

        markerLayer.clearLayers();

        const bounds = [];

        complaints.forEach(function (complaint) {

            if (
                categoryFilter &&
                categoryFilter.value !== "All" &&
                complaint.category !== categoryFilter.value
            ) {
                return;
            }

            if (
                statusFilter &&
                statusFilter.value !== "All" &&
                complaint.status !== statusFilter.value
            ) {
                return;
            }

            const point = getCoordinates(
                complaint.location
            );

            if (!point) {
                return;
            }

            const marker = L.circleMarker(
                point,
                {
                    radius: 9,
                    color: "#ffffff",
                    weight: 2,
                    fillColor:
                        colors[complaint.status] || "#64748b",
                    fillOpacity: 0.95
                }
            ).addTo(markerLayer);

            const popup = document.createElement("div");

            addText(
                popup,
                "strong",
                `Complaint #${complaint.id} · ${complaint.category}`
            );

            addText(
                popup,
                "p",
                complaint.description
            );

            addText(
                popup,
                "p",
                `Ward: ${complaint.ward || "Kalaburagi"}${complaint.address ? " · " + complaint.address : ""}`
            );

            addText(
                popup,
                "p",
                `Status: ${complaint.status}`
            );

            addText(
                popup,
                "small",
                `Reported by ${complaint.user_name || "Citizen"}`
            );

            marker.bindPopup(popup);

            marker.on("click", function () {
                focusComplaintRow(complaint.id);
            });

            bounds.push(point);
        });

        if (fitMap && bounds.length > 0) {

            map.fitBounds(
                bounds,
                {
                    padding: [25, 25],
                    maxZoom: 15
                }
            );

        } else if (fitMap) {

            map.setView(center, 12);

        }
    }


    // Add searchable information to each complaint row.
    function prepareTableRows() {

        document
            .querySelectorAll("#complaintRows tr")
            .forEach(function (row) {

                if (!row.querySelector("td")) {
                    return;
                }

                const titleText = row.querySelector("td b")?.textContent || "";
                const idMatch = titleText.match(/#(\d+)/);

                row.dataset.id = titleText;
                row.dataset.complaintId = idMatch ? idMatch[1] : "";

                row.dataset.search =
                    row.textContent.toLowerCase();

                row.dataset.status =
                    row.querySelector(".status")
                        ?.textContent.trim() || "";
            });
    }


    // Search and filter the complaint table and update count.
    function renderTable() {

        const searchTerm =
            (searchInput ? searchInput.value : "").trim().toLowerCase();

        const selectedStatus =
            tableStatus ? tableStatus.value : "All";

        const rows = Array.from(
            document.querySelectorAll("#complaintRows tr[data-id]")
        );

        let visibleCount = 0;

        rows.forEach(function (row) {

            const matchesSearch =
                !searchTerm ||
                (row.dataset.search || "").includes(searchTerm);

            const matchesStatus =
                selectedStatus === "All" ||
                row.dataset.status === selectedStatus;

            const show = matchesSearch && matchesStatus;

            row.hidden = !show;
            if (show) {
                visibleCount += 1;
            }
        });

        if (resultCount && rows.length > 0) {
            resultCount.textContent =
                visibleCount === rows.length
                    ? `${rows.length} ${rows.length === 1 ? "report" : "reports"}`
                    : `${visibleCount} of ${rows.length} reports`;
        }
    }


    // Update the dashboard numbers.
    function updateStatistics(stats) {

        if (!stats) {
            return;
        }

        const totalEl = document.getElementById("statTotal");
        const pendingEl = document.getElementById("statPending");
        const progressEl = document.getElementById("statProgress");
        const resolvedEl = document.getElementById("statResolved");

        if (totalEl) totalEl.textContent = stats.total ?? 0;
        if (pendingEl) pendingEl.textContent = stats.pending ?? 0;
        if (progressEl) progressEl.textContent = stats.progress ?? 0;
        if (resolvedEl) resolvedEl.textContent = stats.resolved ?? 0;
    }


    // Keep existing table rows' status badges & data attributes aligned with latest API data.
    function syncExistingRows(items) {

        const byId = new Map();
        items.forEach(function (item) {
            byId.set(String(item.id), item);
        });

        document
            .querySelectorAll("#complaintRows tr[data-complaint-id]")
            .forEach(function (row) {
                const updated = byId.get(row.dataset.complaintId);
                if (!updated) {
                    return;
                }

                row.dataset.status = updated.status;

                const badge = row.querySelector(".status");
                if (badge) {
                    const slug = String(updated.status || "Pending")
                        .toLowerCase()
                        .trim()
                        .replace(/\s+/g, "-");
                    badge.className = `status status-${slug}`;
                    badge.textContent = updated.status;
                }

                const select = row.querySelector(".status-form select[name='status']");
                if (select && document.activeElement !== select) {
                    select.value = updated.status;
                }
            });

        renderTable();
    }


    // Fetch fresh complaint data from Flask.
    function refreshData() {

        if (refreshButton) {
            refreshButton.disabled = true;
        }

        return fetch("/api/complaints", {
            headers: {
                "Accept": "application/json"
            }
        })

        .then(function (response) {

            if (!response.ok) {
                throw new Error("Could not refresh complaint data.");
            }

            return response.json();

        })

        .then(function (data) {

            complaints = data.complaints || [];

            updateStatistics(data.stats);

            syncExistingRows(complaints);

            renderMarkers(false);

        })

        .catch(function (error) {

            console.warn(
                "Live refresh unavailable:",
                error
            );

        })

        .finally(function () {

            if (refreshButton) {
                refreshButton.disabled = false;
            }

        });
    }


    // Initial setup.
    prepareTableRows();

    renderMarkers(true);

    renderTable();


    // Map filters.
    if (categoryFilter) {
        categoryFilter.addEventListener(
            "change",
            function () {
                renderMarkers(true);
            }
        );
    }

    if (statusFilter) {
        statusFilter.addEventListener(
            "change",
            function () {
                renderMarkers(true);
            }
        );
    }


    // Table filters.
    if (searchInput) {
        searchInput.addEventListener(
            "input",
            renderTable
        );
    }

    if (tableStatus) {
        tableStatus.addEventListener(
            "change",
            renderTable
        );
    }


    // Manual refresh.
    if (refreshButton) {
        refreshButton.addEventListener(
            "click",
            refreshData
        );
    }


    // Automatic refresh every 20 seconds.
    window.setInterval(
        refreshData,
        20000
    );


    // Fix map display after page layout loads.
    window.setTimeout(
        function () {
            map.invalidateSize();
        },
        250
    );

});