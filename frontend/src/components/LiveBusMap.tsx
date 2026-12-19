"use client";

import "leaflet/dist/leaflet.css";
import { useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
} from "react-leaflet";
import type { LatestGpsSnapshot, ParentTripContext } from "@/lib/api-client";

interface LiveBusMapProps {
  context: ParentTripContext;
  latestGps: LatestGpsSnapshot | null;
}

export default function LiveBusMap({ context, latestGps }: LiveBusMapProps) {
  const [tileError, setTileError] = useState(false);

  const polylinePositions: [number, number][] = context.geometry.map((pt) => [
    pt.latitude,
    pt.longitude,
  ]);

  const center: [number, number] = latestGps
    ? [latestGps.latitude, latestGps.longitude]
    : polylinePositions[0] ?? [11.0168, 76.9558];

  return (
    <div className="space-y-2">
      {tileError && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          OpenStreetMap tiles could not be loaded. Textual bus status and
          coordinates below remain active.
        </div>
      )}

      <div className="h-80 w-full overflow-hidden rounded-xl border border-slate-200">
        <MapContainer
          center={center}
          zoom={13}
          scrollWheelZoom={true}
          className="h-full w-full"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            eventHandlers={{
              tileerror: () => setTileError(true),
            }}
          />

          {polylinePositions.length > 1 && (
            <Polyline
              positions={polylinePositions}
              pathOptions={{ color: "#334155", weight: 4, opacity: 0.7 }}
            />
          )}

          {context.stops.map((stop) => (
            <CircleMarker
              key={stop.stop_id}
              center={[stop.latitude, stop.longitude]}
              radius={stop.is_assigned_stop ? 8 : 5}
              pathOptions={{
                color: stop.is_assigned_stop ? "#059669" : "#64748b",
                fillColor: stop.is_assigned_stop ? "#10b981" : "#94a3b8",
                fillOpacity: 0.9,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">{stop.stop_name}</p>
                  <p>
                    Stop #{stop.stop_sequence}
                    {stop.is_assigned_stop ? " (Assigned Stop)" : ""}
                  </p>
                  <p>
                    Scheduled:{" "}
                    {new Date(stop.scheduled_arrival_at).toLocaleTimeString()}
                  </p>
                </div>
              </Popup>
            </CircleMarker>
          ))}

          {latestGps && (
            <CircleMarker
              center={[latestGps.latitude, latestGps.longitude]}
              radius={10}
              pathOptions={{
                color: "#1d4ed8",
                fillColor: "#2563eb",
                fillOpacity: 1,
                weight: 3,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">{context.bus_code}</p>
                  <p>Speed: {latestGps.speed_kmh.toFixed(1)} km/h</p>
                  <p>Freshness: {latestGps.freshness}</p>
                  <p>
                    Last seen:{" "}
                    {new Date(latestGps.recorded_at).toLocaleTimeString()}
                  </p>
                </div>
              </Popup>
            </CircleMarker>
          )}
        </MapContainer>
      </div>
    </div>
  );
}
