const API_BASE = "http://127.0.0.1:8000";
const TOKEN_KEY = "seatdesk_token";

function buildTripsUrl(origin, destination, maxFare) {
  const params = [];
  if (origin) {
    params.push("origin=" + encodeURIComponent(origin));
  }
  if (destination) {
    params.push("destination=" + encodeURIComponent(destination));
  }
  if (maxFare) {
    params.push("max_fare=" + encodeURIComponent(maxFare));
  }
  const queryString = params.length ? "?" + params.join("&") : "";
  return API_BASE + "/trips" + queryString;
}

function fetchTripsRaw(origin, destination, maxFare) {
  const url = buildTripsUrl(origin, destination, maxFare);
  return fetch(url);
}

function loginRequest(email, password) {
  return fetch(API_BASE + "/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: email, password: password })
  });
}

function createBookingRequest(tripId, token) {
  return fetch(API_BASE + "/bookings", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer " + token
    },
    body: JSON.stringify({ trip_id: Number(tripId), seats: 1 })
  });
}
