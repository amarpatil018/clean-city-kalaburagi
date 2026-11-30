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

    // Create map centred on Kalaburagi
    const map = L.map("complaint-map").setView(
        [17.3297, 76.8343],
        12
    );

    // Add OpenStreetMap tiles
    L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors"
        }
    ).addTo(map);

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

    // Store marker positions
    const markerCoordinates = [];

    // Add one coloured marker for each complaint
    complaints.forEach(function (complaint) {

        if (
            typeof complaint.location !== "string" ||
            !complaint.location.trim()
        ) {
            return;
        }

        // Expected location format: latitude, longitude
        const coordinates = complaint.location.split(",");

        if (coordinates.length !== 2) {
            return;
        }

        const latitude = Number(coordinates[0].trim());
        const longitude = Number(coordinates[1].trim());

        // Validate coordinates
        if (
            !Number.isFinite(latitude) ||
            !Number.isFinite(longitude) ||
            latitude < -90 ||
            latitude > 90 ||
            longitude < -180 ||
            longitude > 180
        ) {
            return;
        }

        const statusColor = getStatusColor(complaint.status);

        // Create coloured circle marker
        const marker = L.circleMarker(
            [latitude, longitude],
            {
                radius: 10,
                fillColor: statusColor,
                color: "#ffffff",
                weight: 2.5,
                opacity: 1,
                fillOpacity: 0.9
            }
        ).addTo(map);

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

        // Save marker position
        markerCoordinates.push([
            latitude,
            longitude
        ]);

    });

    // Zoom to show all complaint markers
    if (markerCoordinates.length > 0) {

        map.fitBounds(
            L.latLngBounds(markerCoordinates),
            {
                padding: [30, 30],
                maxZoom: 15
            }
        );

    }

    // Fix map display sizing
    setTimeout(function () {
        map.invalidateSize();
    }, 300);

    console.log("Complaint map loaded with status colours.");

});