document.addEventListener("DOMContentLoaded", async () => {
  const user = await initAuthLayout(["admin", "operateur"]);
  if (!user) return;

  try {
    const [dash, stats] = await Promise.all([
      apiFetch("/api/dashboard"),
      apiFetch("/api/stats?periode=semaine"),
    ]);

    // 1. 5 Cartes KPI
    document.getElementById("kpi-points").textContent = dash.kpi.nb_points;
    document.getElementById("kpi-kg").textContent = `${dash.kpi.kg_a_collecter} kg`;
    document.getElementById("kpi-prio").textContent = dash.kpi.nb_points_prioritaires;
    document.getElementById("kpi-camions").textContent =
      `${dash.kpi.camions_disponibles} / ${dash.kpi.camions_total}`;
    document.getElementById("kpi-capacite").textContent =
      `${dash.kpi.capacite_disponible_kg} kg`;

    // 2. Bandeau alerte capacité
    const alerte = document.getElementById("alerte-capacite");
    if (dash.alerte_capacite) {
      alerte.textContent =
        `Attention : les déchets à collecter (${dash.kpi.kg_a_collecter} kg) dépassent la capacité disponible (${dash.kpi.capacite_disponible_kg} kg) de ${dash.ecart_capacite_kg} kg. Activez le multi-voyages lors de la planification.`;
      alerte.classList.remove("hidden");
    }

    // 3. Barres « Déchets par priorité »
    const prioLabels = { haute: "Haute", moyenne: "Moyenne", basse: "Basse" };
    const barsHtml = ["haute", "moyenne", "basse"]
      .map((p) => {
        const info = dash.repartition_priorite[p] || { kg: 0, pourcentage: 0 };
        return `
          <div class="prio-row">
            <div class="prio-header">
              <span><strong>${prioLabels[p]}</strong></span>
              <span>${info.kg} kg (${info.pourcentage}%)</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill fill-${p}" style="width: ${info.pourcentage}%"></div>
            </div>
          </div>
        `;
      })
      .join("");
    document.getElementById("prio-bars").innerHTML = barsHtml;

    // 4. Top 5 points critiques (échappé contre XSS)
    const tbody = document.getElementById("top5-body");
    if (dash.top5_critiques.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5">Aucun point critique</td></tr>';
    } else {
      tbody.innerHTML = dash.top5_critiques
        .map(
          (pt) => `
          <tr>
            <td><strong>${escapeHtml(pt.nom)}</strong></td>
            <td>${escapeHtml(pt.type)}</td>
            <td>${escapeHtml(pt.niveau_remplissage)} (${pt.taux_remplissage_pct}%)</td>
            <td>${pt.kg_estime} kg</td>
            <td><span class="badge badge-${escapeHtml(pt.priorite)}">${escapeHtml(pt.priorite)}</span></td>
          </tr>
        `
        )
        .join("");
    }

    // 5. Graphique Chart.js
    const evo = stats.evolution || [];
    const ctx = document.getElementById("chart-dashboard").getContext("2d");
    new Chart(ctx, {
      type: "bar",
      data: {
        labels: evo.length ? evo.map((e) => e.date) : ["Aucune tournée"],
        datasets: [
          {
            label: "Kg collectés",
            data: evo.length ? evo.map((e) => e.kg_collectes) : [0],
            backgroundColor: "#16a34a",
          },
          {
            label: "Distance (km)",
            data: evo.length ? evo.map((e) => e.distance_km) : [0],
            backgroundColor: "#f59e0b",
          },
        ],
      },
      options: { responsive: true, scales: { y: { beginAtZero: true } } },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
});