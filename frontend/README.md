# RoutePulse frontend

React 19, TypeScript and Vite power the campus transport dashboard. Tailwind CSS styles the interface. React Leaflet displays maps and Recharts displays operating metrics.

## Local development

Start the [FastAPI backend](../backend/README.md) first. Use Node.js 24 and npm from a second terminal at the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

Open [RoutePulse](http://localhost:5173). The Axios client defaults to `http://localhost:8000` and adds `/api/v1` when needed. To use another backend, copy `.env.example` to `.env.local` in `frontend/`, set `VITE_API_BASE_URL` and restart Vite. Allow the frontend origin in the backend CORS settings.

## Dashboard

| Page | What to check |
| --- | --- |
| Operations | Select a route and stop. The map popup and stop panel share the next scheduled arrival. Demand is a daily count. Bus markers group vehicles at configured starting stops. |
| Simulation Scenarios | Select a scenario and choose **Run Optimization**. Review feasibility, passenger coverage, costs and timetable changes. |
| Performance Lab | Select a saved evaluation or choose **Run analysis**. Compare original and updated assignments by bus and route. Open stop activity and trip schedules for details. |

The maps use saved route shapes and OpenStreetMap tiles. A change in assigned buses or departure times can leave the road shape unchanged. See [architecture](../docs/architecture.md#maps-and-visualizations) for map data and [integration](../docs/INTEGRATION.md) for API contracts.

## Verification

Run these checks from `frontend/`. The tests use Node's built-in TypeScript support.

```powershell
node --test tests/*.test.mjs
npm run lint
npm run build
```

For a browser check, open the scenario, saved run and bus menus with the keyboard. Use Escape to close them and check that the page stays in place. Repeat with the trip schedule on a narrow screen. Use `npm run preview` to serve `dist/` after building. If preview uses a different origin, include it in `ROUTEPULSE_CORS_ORIGINS`.
