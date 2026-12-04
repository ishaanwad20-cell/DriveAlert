import { CalendarClock } from "lucide-react";

import { PlaceholderModulePage } from "../components/PlaceholderModulePage";

export function ShiftManagementPage() {
  return (
    <PlaceholderModulePage
      title="Shift Management"
      description="Driver duty roster, shift compliance tracking, and rest-window administration aligned with backend driver shift statuses."
      targetModule="Module 11"
      icon={CalendarClock}
      plannedCapabilities={[
        "Driver shift schedule timeline (ON_DUTY / DRIVING / BREAK / OFF_DUTY)",
        "Session duration and cumulative driving-time tracking",
        "Scheduled rest compliance alerts and handoff rules",
        "Driver-to-vehicle assignment management"
      ]}
      backendContractNotes={[
        "PATCH /api/drivers/{driver_id}",
        "GET   /api/sessions",
        "PATCH /api/devices/{device_id}/assignment"
      ]}
    />
  );
}
