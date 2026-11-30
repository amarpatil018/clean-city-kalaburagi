
document.addEventListener("DOMContentLoaded", function () {

    const mapElement = document.getElementById("complaint-map");

    if (!mapElement) {
        console.error("Complaint map element not found.");
        return;
    }

    if (typeof L === "undefined") {
        mapElement.innerHTML =
            "Map could not load. Check your internet connection.";
        return;
    }

    const dataElement = document.getElementById("complaints-data");

    if (!dataElement) {
        console.error("Complaint data element not found.");
        return;
    }

    let complaints = [];

    try {
        complaints = JSON.parse(dataElement.textContent);
    } catch (error) {
        console.error("Complaint data error:", error);
        return;
    }

    // Centre map on Kalaburagi
    const map = L.map("complaint-map").setView(
        [17.3297, 76.8343],
        12
    );

    // OpenStreetMap layer
    L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap contributors"
        }
    ).addTo(map);

    const markerCoordinates = [];

    complaints.forEach(function (complaint) {

        if (
            typeof complaint.location !== "string" ||
            !complaint.location.trim()
        ) {
            return;
        }

        const coordinates = complaint.location.split(",");

        if (coordinates.length !== 2) {
            return;
        }

        const latitude = Number(coordinates[0].trim());
        const longitude = Number(coordinates[1].trim());

        if (
            !Number.isFinite(latitude) ||
            !Number.isFinite(longitude) ||
            latitude < -90 || latitude > 90 ||
            longitude < -180 || longitude > 180
        ) {
            return;
        }

        const marker = L.marker([
            latitude,
            longitude
        ]).addTo(map);

        const popup = document.createElement("div");

        const heading = document.createElement("strong");
        heading.textContent = "Complaint #" + complaint.id;

        const category = document.createElement("p");
        category.textContent = "Category: " + (complaint.category || "");

        const description = document.createElement("p");
        description.textContent =
            "Description: " + (complaint.description || "");

        const status = document.createElement("p");
        status.textContent = "Status: " + (complaint.status || "");

        popup.appendChild(heading);
        popup.appendChild(category);
        popup.appendChild(description);
        popup.appendChild(status);

        marker.bindPopup(popup);

        markerCoordinates.push([latitude, longitude]);
    });

    if (markerCoordinates.length > 0) {
        map.fitBounds(
            L.latLngBounds(markerCoordinates),
            {
                padding: [30, 30],
                maxZoom: 15
            }
        );
    }

    setTimeout(function () {
        map.invalidateSize();
    }, 300);

    console.log("Complaint map loaded successfully.");
});
