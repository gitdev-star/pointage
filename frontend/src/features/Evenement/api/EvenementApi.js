import hrClient from "../../../api/hrClient";

// Avec un fichier, l'envoi se fait en formulaire ; sinon en JSON
const corps = (data) => {
  if (!data.document) return data;
  const form = new FormData();
  Object.entries(data).forEach(([cle, valeur]) => {
    if (valeur !== null && valeur !== undefined) form.append(cle, valeur);
  });
  return form;
};

export const eventService = {
  // =============================
  // LEAVE REQUESTS
  // =============================

  async getRequests(params = {}) {
    const response = await hrClient.get(
      "leaves/requests/",
      { params }
    );

    return response.data.results ?? response.data;
  },

  async createRequest(data) {
    const response = await hrClient.post(
      "leaves/requests/",
      corps(data)
    );

    return response.data;
  },

  async updateRequest(id, data) {
    const response = await hrClient.patch(`leaves/requests/${id}/`, corps(data));

    return response.data;
  },

async exportRequests(params = {}) {
  const response = await hrClient.get(
    "leaves/requests/export/",
    {
      params,
      responseType: "blob",
    }
  );

  const blob = new Blob(
    [response.data],
    {
      type:
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
  );

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");

  const disposition =
    response.headers["content-disposition"];

  const filenameMatch = disposition?.match(
    /filename="?([^"]+)"?/
  );

  link.href = url;
  link.download = filenameMatch?.[1]
    || `evenements_${new Date()
      .toISOString()
      .slice(0, 7)}.xlsx`;

  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);

  URL.revokeObjectURL(url);
},

  // =============================
  // TYPES
  // =============================

  async getTypes() {
    const response = await hrClient.get(
      "leaves/types/?page_size=100"
    );

    return response.data.results ?? response.data;
  },

  async createType(data) {
    const response = await hrClient.post(
      "leaves/types/",
      data
    );

    return response.data;
  },

  async updateType(id, data) {
    const response = await hrClient.patch(
      `leaves/types/${id}/`,
      data
    );

    return response.data;
  },
};