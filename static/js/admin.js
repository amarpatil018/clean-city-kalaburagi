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


    // Draw complaint markers on the map.
    function renderMarkers(fitMap = false) {

        markerLayer.clearLayers();

        const bounds = [];

        complaints.forEach(function (complaint) {

            if (
                categoryFilter.value !== "All" &&
                complaint.category !== categoryFilter.value
            ) {
                return;
            }

            if (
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
                `Status: ${complaint.status}`
            );

            addText(
                popup,
                "small",
                `Reported by ${complaint.user_name || "Citizen"}`
            );

            marker.bindPopup(popup);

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

                row.dataset.id =
                    row.querySelector("td b")?.textContent || "";

                row.dataset.search =
                    row.textContent.toLowerCase();

                row.dataset.status =
                    row.querySelector(".status")
                        ?.textContent.trim() || "";
            });
    }


    // Search and filter the complaint table.
    function renderTable() {

        const searchTerm =
            (searchInput.value || "").toLowerCase();

        const selectedStatus =
            tableStatus.value;

        document
            .querySelectorAll("#complaintRows tr[data-id]")
            .forEach(function (row) {

                const matchesSearch =
                    row.dataset.search.includes(searchTerm);

                const matchesStatus =
                    selectedStatus === "All" ||
                    row.dataset.status === selectedStatus;

                row.hidden = !(
                    matchesSearch && matchesStatus
                );
            });
    }


    // Update the dashboard numbers.
    function updateStatistics(stats) {

        if (!stats) {
            return;
        }

        document.getElementById("statTotal").textContent =
            stats.total;

        document.getElementById("statPending").textContent =
            stats.pending;

        document.getElementById("statProgress").textContent =
            stats.progress;

        document.getElementById("statResolved").textContent =
            stats.resolved;
    }


    // Fetch fresh complaint data from Flask.
    function refreshData() {

        fetch("/api/complaints", {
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

            renderMarkers(false);

        })

        .catch(function (error) {

            console.warn(
                "Live refresh unavailable:",
                error
            );

        });
    }


    // Initial setup.
    prepareTableRows();

    renderMarkers(true);

    renderTable();


    // Map filters.
    categoryFilter.addEventListener(
        "change",
        function () {
            renderMarkers(true);
        }
    );

    statusFilter.addEventListener(
        "change",
        function () {
            renderMarkers(true);
        }
    );


    // Table filters.
    searchInput.addEventListener(
        "input",
        renderTable
    );

    tableStatus.addEventListener(
        "change",
        renderTable
    );


    // Manual refresh.
    refreshButton.addEventListener(
        "click",
        refreshData
    );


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