import React, { useState } from "react";
import EventTable from "../components/EventTable";
import EventFilter from "../components/EventFilter";
import useLeaveRequests from "../hook/useLeaveRequest";
import useLeaveTypes from "../hook/useLeaveType";
import EvenementModal from "../components/EvenementModal"
import HeuresPermissionDialog from "../components/HeuresPermissionDialog";
import JustificatifDialog from "../components/JustificatifDialog";

export default function LeaveRequestPage() {
  const [filters, setFilters] = useState({
    search: "", leave_type: "", factory: "", date_from: "", date_to: "",
    justificatif_manquant: false,
  });
  const [createDialog, setCreateDialog] = useState(false);
  const [permissionAModifier, setPermissionAModifier] = useState(null);
  const [evenementAJustifier, setEvenementAJustifier] = useState(null);

  const { requests, loading, createRequest, updateRequest, fetchRequests } =
    useLeaveRequests(filters);

  const { leaveTypes } = useLeaveTypes();

  const handleFilterChange = (key, val) =>
    setFilters((prev) => ({ ...prev, [key]: val }));

  return (
    <>
      <EventFilter
        filters={filters}
        onChange={handleFilterChange}
        onAdd={() => setCreateDialog(true)}
        onRefresh={fetchRequests}
        leaveTypes={leaveTypes} 
      />

      <EventTable
        requests={requests}
        loading={loading}
        onEditHeures={setPermissionAModifier}
        onJoindre={setEvenementAJustifier}
      />

      <JustificatifDialog
        evenement={evenementAJustifier}
        onClose={() => setEvenementAJustifier(null)}
        onSave={async (id, data) => {
          await updateRequest(id, data);
          setEvenementAJustifier(null);
        }}
      />

      <HeuresPermissionDialog
        permission={permissionAModifier}
        onClose={() => setPermissionAModifier(null)}
        onSave={async (id, heures) => {
          await updateRequest(id, heures);
          setPermissionAModifier(null);
        }}
      />

      <EvenementModal
        open={createDialog}
        leaveTypes={leaveTypes}
        onClose={() => setCreateDialog(false)}
        onSave={async (data) => {
          await createRequest(data);
          setCreateDialog(false);
        }}
      />
    </>
  );
}