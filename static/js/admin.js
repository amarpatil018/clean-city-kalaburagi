document.addEventListener("DOMContentLoaded", function () {

    // Check that the complaint map exists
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

    // Read complaint data supplied by Flask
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

    // Layer group so markers can be cleared and redrawn cleanly when filters change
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

    // Render markers matching the selected category and status filters
    function renderMarkers() {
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

    renderMarkers();

    if (categoryFilter) {
        categoryFilter.addEventListener("change", renderMarkers);
    }

    if (statusFilter) {
        statusFilter.addEventListener("change", renderMarkers);
    }

    // Fix map display sizing
    setTimeout(function () {
        map.invalidateSize();
    }, 300);

    console.log("Complaint map with filters loaded successfully.");

});