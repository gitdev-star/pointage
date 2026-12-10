import React from "react";
import {
  Paper, Table, TableBody, TableCell, TableContainer,
  TableHead, Chip, TableRow, Checkbox, CircularProgress, TablePagination
} from "@mui/material";
import { formatDateFR } from "../../../utils/dateUtils";
// Libellé et couleur du statut de l'employé.
const STATUTS = {
  ACTIVE:     { label: "Actif",    color: "success" },
  ON_LEAVE:   { label: "En congé", color: "warning" },
  TERMINATED: { label: "Inactif",  color: "default" },
};


export default function EmployeeDocumentTable({
  employees,
  selectedIds,
  loading,
  page,
  total,
  rowsPerPage,
  onPageChange,
  onToggleOne,
  onToggleAll,
}) {

  return (
    <Paper elevation={2}>
       <TableContainer sx={{ maxHeight: 520, overflow: "auto" }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow sx={{ backgroundColor: "#f5f5f5" }}>
              <TableCell padding="checkbox">
                <Checkbox
                  checked={employees.length > 0 && selectedIds.length === employees.length}
                  indeterminate={selectedIds.length > 0 && selectedIds.length < employees.length}
                  onChange={onToggleAll}
                />
              </TableCell>
              <TableCell><strong>Matricule</strong></TableCell>
              <TableCell><strong>Nom</strong></TableCell>
              <TableCell><strong>Prénom</strong></TableCell>
              <TableCell><strong>Poste</strong></TableCell>
              <TableCell><strong>Date d'embauche</strong></TableCell>
              <TableCell><strong>Département</strong></TableCell>
              <TableCell><strong>Site</strong></TableCell>
              <TableCell><strong>Statut</strong></TableCell>
            </TableRow>
          </TableHead>

          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 5 }}>
                  <CircularProgress size={28} />
                </TableCell>
              </TableRow>
            ) : employees.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 5 }}>
                  Aucun employé trouvé
                </TableCell>
              </TableRow>
            ) : (
              employees.map((emp) => (
                <TableRow
                  key={emp.employee_id}
                  hover
                  selected={selectedIds.includes(emp.employee_id)}
                  onClick={() => onToggleOne(emp.employee_id)}
                  sx={{ cursor: "pointer" }}
                >
                  <TableCell padding="checkbox">
                    <Checkbox
                      checked={selectedIds.includes(emp.employee_id)}
                      onClick={(e) => e.stopPropagation()}
                      onChange={() => onToggleOne(emp.employee_id)}
                    />
                  </TableCell>
                  <TableCell>{emp.employee_id}</TableCell>
                  <TableCell>{emp.last_name}</TableCell>
                  <TableCell>{emp.first_name}</TableCell>
                  <TableCell>{emp.job_title_name || emp.job_title || "—"}</TableCell>
                  <TableCell>{formatDateFR(emp.hire_date)}</TableCell>
                  <TableCell>{emp.department_name || "—"}</TableCell>
                  <TableCell>{emp.factory_name || "—"}</TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      variant="outlined"
                      label={STATUTS[emp.status]?.label || emp.status || "—"}
                      color={STATUTS[emp.status]?.color || "default"}
                    />
                  </TableCell>

                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>
      <TablePagination
  component="div"
  count={total}
  page={page}
  onPageChange={(_, newPage) => onPageChange(newPage)}
  rowsPerPage={rowsPerPage}
  rowsPerPageOptions={[rowsPerPage]}
  labelRowsPerPage="Lignes par page"
  labelDisplayedRows={({ from, to, count }) => `${from}–${to} sur ${count}`}
/>
    </Paper>
  );
}