document.addEventListener("DOMContentLoaded", function () {

    // =====================================
    // COMPLAINT LIST SEARCH & FILTERING
    // =====================================
    const searchInput = document.getElementById("complaint-search");
    const listCategoryFilter = document.getElementById("list-category-filter");
    const listStatusFilter = document.getElementById("list-status-filter");
    const complaintCards = Array.from(document.querySelectorAll(".complaint-card"));
    const noMatchMessage = document.getElementById("no-matching-complaints");

    function filterComplaintCards() {
        if (complaintCards.length === 0) {
            return;
        }

        const query = searchInput ? searchInput.value.trim().toLowerCase() : "";
        const selectedCategory = listCategoryFilter ? listCategoryFilter.value : "All";
        const selectedStatus = listStatusFilter ? listStatusFilter.value : "All";

        let visibleCount = 0;

        complaintCards.forEach(function (card) {
            const cardCategory = card.getAttribute("data-category") || "";
            const cardStatus = card.getAttribute("data-status") || "";
            const cardText = card.textContent.toLowerCase();

            const matchesSearch = !query || cardText.includes(query);
            const matchesCategory = selectedCategory === "All" || cardCategory === selectedCategory;
            const matchesStatus = selectedStatus === "All" || cardStatus === selectedStatus;

            if (matchesSearch && matchesCategory && matchesStatus) {
                card.style.display = "";
                visibleCount += 1;
            } else {
                card.style.display = "none";
            }
        });

        if (noMatchMessage) {
            noMatchMessage.style.display = visibleCount === 0 ? "block" : "none";
        }
    }

    if (searchInput) {
        searchInput.addEventListener("input", filterComplaintCards);
    }

    if (listCategoryFilter) {
        listCategoryFilter.addEventListener("change", filterComplaintCards);
    }

    if (listStatusFilter) {
        listStatusFilter.addEventListener("change", filterComplaintCards);
    }

    // =====================================
    // KALABURAGI LEAFLET COMPLAINT MAP
    // =====================================
    const mapElement = document.getElementById("complaint-map");

    if (!mapElement) {
        console.error("Complaint map element not found.");
        return;
    }

    // Check that Leaflet has loaded
    if (typeof L === "undefined") {
        console.error("Leaflet library could not be loaded.");
        mapElement.innerHTML = "Map could not be loaded. Please check your internet connection.";
        return;
    }

    // Read initial complaint data supplied by Flask
    const dataElement = document.getElementById("complaints-data");

    if (!dataElement) {
        console.error("Complaint data element not found.");
        return;
    }

    let complaints = [];

    try {
        complaints = JSON.parse(dataElement.textContent);
    } catch (error) {
        console.error("Could not read complaint data:", error);
        return;
    }

    const defaultCenter = [17.3297, 76.8343];
    const defaultZoom = 12;

    // Create map centred on Kalaburagi
    const map = L.map("complaint-map").setView(
        defaultCenter,
        defaultZoom
    );

    // Add OpenStreetMap tiles
    L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors"
        }
    ).addTo(map);

    // Layer group so markers can be cleared and redrawn cleanly when filters or data change
    const markersLayer = L.layerGroup().addTo(map);

    const categoryFilter = document.getElementById("map-category-filter");
    const statusFilter = document.getElementById("map-status-filter");

    // Choose marker colour based on complaint status
    function getStatusColor(status) {
        if (status === "Resolved") {
            return "#23834c"; // Green for Resolved
        }
        if (status === "In Progress") {
            return "#d97706"; // Amber/Orange for In Progress
        }
        return "#dc2626"; // Red for Pending (default)
    }

    // Parse and validate "latitude, longitude" string
    function parseCoordinates(locationString) {
        if (
            typeof locationString !== "string" ||
            !locationString.trim()
        ) {
            return null;
        }

        const coordinates = locationString.split(",");

        if (coordinates.length !== 2) {
            return null;
        }

        const latitude = Number(coordinates[0].trim());
        const longitude = Number(coordinates[1].trim());

        if (
            !Number.isFinite(latitude) ||
            !Number.isFinite(longitude) ||
            latitude < -90 ||
            latitude > 90 ||
            longitude < -180 ||
            longitude > 180
        ) {
            return null;
        }

        return [latitude, longitude];
    }

    // Update top stat cards if present
    function updateStatCards(stats) {
        if (!stats) {
            return;
        }

        const statParagraphs = document.querySelectorAll(".dashboard-stats .stat-card p");
        if (statParagraphs.length === 4) {
            statParagraphs[0].textContent = stats.total;
            statParagraphs[1].textContent = stats.pending;
            statParagraphs[2].textContent = stats.progress;
            statParagraphs[3].textContent = stats.resolved;
        }
    }

    // Render markers matching the selected category and status filters
    function renderMarkers(shouldFitBounds) {
        markersLayer.clearLayers();

        const selectedCategory = categoryFilter ? categoryFilter.value : "All";
        const selectedStatus = statusFilter ? statusFilter.value : "All";
        const markerCoordinates = [];

        complaints.forEach(function (complaint) {
            const matchesCategory =
                selectedCategory === "All" ||
                complaint.category === selectedCategory;

            const matchesStatus =
                selectedStatus === "All" ||
                complaint.status === selectedStatus;

            if (!matchesCategory || !matchesStatus) {
                return;
            }

            const coords = parseCoordinates(complaint.location);
            if (!coords) {
                return;
            }

            const statusColor = getStatusColor(complaint.status);

            const marker = L.circleMarker(
                coords,
                {
                    radius: 10,
                    fillColor: statusColor,
                    color: "#ffffff",
                    weight: 2.5,
                    opacity: 1,
                    fillOpacity: 0.9
                }
            );

            // Create popup using safe text nodes
            const popup = document.createElement("div");

            const heading = document.createElement("strong");
            heading.textContent = "Complaint #" + complaint.id;

            const category = document.createElement("p");
            category.textContent = "Category: " + (complaint.category || "");

            const description = document.createElement("p");
            description.textContent = "Description: " + (complaint.description || "");

            const status = document.createElement("p");
            status.textContent = "Status: " + (complaint.status || "");

            popup.appendChild(heading);
            popup.appendChild(category);
            popup.appendChild(description);
            popup.appendChild(status);

            marker.bindPopup(popup);
            marker.addTo(markersLayer);

            markerCoordinates.push(coords);
        });

        if (shouldFitBounds) {
            if (markerCoordinates.length > 0) {
                map.fitBounds(
                    L.latLngBounds(markerCoordinates),
                    {
                        padding: [30, 30],
                        maxZoom: 15
                    }
                );
            } else {
                map.setView(defaultCenter, defaultZoom);
            }
        }
    }

    // Fetch latest complaints from Flask without reloading the page
    function refreshComplaintsFromServer() {
        fetch("/api/complaints")
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Network response was not ok");
                }
                return response.json();
            })
            .then(function (data) {
                if (data && Array.isArray(data.complaints)) {
                    const previousCount = complaints.length;
                    complaints = data.complaints;
                    updateStatCards(data.stats);

                    const hasOpenPopup = map._popup && map._popup.isOpen();
                    const shouldFit = !hasOpenPopup && complaints.length !== previousCount;
                    renderMarkers(shouldFit);
                }
            })
            .catch(function (error) {
                console.warn("Background complaint refresh skipped:", error);
            });
    }

    renderMarkers(true);

    if (categoryFilter) {
        categoryFilter.addEventListener("change", function () {
            renderMarkers(true);
        });
    }

    if (statusFilter) {
        statusFilter.addEventListener("change", function () {
            renderMarkers(true);
        });
    }

    // Poll every 20 seconds for new complaints or status changes
    setInterval(refreshComplaintsFromServer, 20000);

    // Fix map display sizing
    setTimeout(function () {
        map.invalidateSize();
    }, 300);

    console.log("Admin dashboard map and complaint filters loaded.");

});