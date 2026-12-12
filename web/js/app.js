(function () {
  const loginForm = document.getElementById("login-form");
  const emailInput = document.getElementById("email");
  const passwordInput = document.getElementById("password");
  const searchForm = document.getElementById("search-form");
  const originInput = document.getElementById("origin");
  const destinationInput = document.getElementById("destination");
  const maxFareInput = document.getElementById("max-fare");
  const messageEl = document.getElementById("message");
  const tripListEl = document.getElementById("trip-list");

  function clearTripList() {
    while (tripListEl.firstChild) {
      tripListEl.removeChild(tripListEl.firstChild);
    }
  }

  function renderTrips(items) {
    clearTripList();
    if (!items || items.length === 0) {
      const emptyEl = document.createElement("p");
      emptyEl.className = "empty";
      emptyEl.textContent = "No trips found";
      tripListEl.appendChild(emptyEl);
      return;
    }

    items.forEach(function (trip) {
      const card = document.createElement("article");
      card.className = "trip-card";

      const title = document.createElement("h3");
      title.textContent = trip.origin + " to " + trip.destination;
      card.appendChild(title);

      const opLine = document.createElement("p");
      opLine.textContent = trip.operator + " - " + trip.bus_type;
      card.appendChild(opLine);

      const depLine = document.createElement("p");
      depLine.textContent = trip.departure_at;
      card.appendChild(depLine);

      const fareLine = document.createElement("p");
      fareLine.textContent = "INR " + trip.fare_inr;
      card.appendChild(fareLine);

      const seatsLine = document.createElement("p");
      seatsLine.textContent = trip.seats_left + " seats left";
      card.appendChild(seatsLine);

      const bookBtn = document.createElement("button");
      bookBtn.type = "button";
      bookBtn.className = "book-btn";
      bookBtn.setAttribute("data-trip-id", String(trip.id));
      bookBtn.textContent = "Hold 1 Seat";
      card.appendChild(bookBtn);

      tripListEl.appendChild(card);
    });
  }

  function loadTrips(options) {
    const updateMessage = !options || options.updateMessage !== false;
    const origin = originInput.value.trim();
    const destination = destinationInput.value.trim();
    const maxFare = maxFareInput.value.trim();

    if (maxFare !== "" && !/^[1-9]\d*$/.test(maxFare)) {
      messageEl.textContent = "Max fare must be a positive whole number";
      return;
    }

    fetchTripsRaw(origin, destination, maxFare)
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        renderTrips(data.items);
        if (updateMessage) {
          messageEl.textContent = data.total + " trips found";
        }
      })
      .catch(function () {
        messageEl.textContent = "Could not reach SeatDesk";
      });
  }

  searchForm.addEventListener("submit", function (event) {
    event.preventDefault();
    loadTrips({ updateMessage: true });
  });

  loginForm.addEventListener("submit", function (event) {
    event.preventDefault();
    const email = emailInput.value.trim();
    const password = passwordInput.value;

    loginRequest(email, password)
      .then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, status: res.status, data: data };
        });
      })
      .then(function (result) {
        if (result.status === 200 && result.data.access_token) {
          localStorage.setItem(TOKEN_KEY, result.data.access_token);
          messageEl.textContent = "Logged in as " + email;
        } else {
          localStorage.removeItem(TOKEN_KEY);
          if (typeof result.data.detail === "string") {
            messageEl.textContent = result.data.detail;
          } else {
            messageEl.textContent = "Login failed";
          }
        }
      })
      .catch(function () {
        messageEl.textContent = "Could not reach SeatDesk";
      });
  });

  tripListEl.addEventListener("click", function (event) {
    if (!event.target || !event.target.classList.contains("book-btn")) {
      return;
    }
    const tripId = event.target.getAttribute("data-trip-id");
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) {
      messageEl.textContent = "Please log in first";
      return;
    }

    createBookingRequest(tripId, token)
      .then(function (res) {
        return res.json().then(function (data) {
          return { status: res.status, data: data };
        });
      })
      .then(function (result) {
        if (result.status === 201) {
          messageEl.textContent =
            "Seat held: booking #" + result.data.id + ", INR " + result.data.amount_inr;
          loadTrips({ updateMessage: false });
        } else if (typeof result.data.detail === "string") {
          messageEl.textContent = result.data.detail;
        } else {
          messageEl.textContent = "Booking failed";
        }
      })
      .catch(function () {
        messageEl.textContent = "Could not reach SeatDesk";
      });
  });

  document.addEventListener("DOMContentLoaded", function () {
    loadTrips({ updateMessage: true });
  });
})();
