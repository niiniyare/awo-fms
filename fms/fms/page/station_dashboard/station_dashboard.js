frappe.pages["station-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "Station Dashboard",
		single_column: true,
	});

	frappe.require([
		"/assets/fms/css/station_dashboard.css",
	], () => {
		const dash = new StationDashboard(page);
		dash.init();
	});
};

class StationDashboard {
	constructor(page) {
		this.page = page;
		this.company = null;
		this.refresh_interval = null;
		this.chart_hourly = null;
		this.chart_fuel = null;
		this.REFRESH_MS = 5 * 60 * 1000; // 5 min
	}

	init() {
		this._build_skeleton();
		this._add_company_selector();
		this.refresh();
		this._start_auto_refresh();
	}

	_build_skeleton() {
		$(this.page.body).html(`
			<div class="fms-dashboard">
				<!-- Section A: Status -->
				<div class="fms-section fms-status-bar" id="fms-status-bar">
					<div class="fms-status-shift">
						<span class="fms-badge" id="fms-shift-badge">Loading…</span>
					</div>
					<div class="fms-status-meta">
						<span id="fms-attendant-status"></span>
						<span id="fms-gl-status"></span>
					</div>
				</div>

				<!-- Section B: Quick Actions -->
				<div class="fms-section fms-actions">
					<button class="btn btn-success fms-btn" id="fms-btn-close-shift">
						Close Shift
					</button>
					<button class="btn btn-warning fms-btn" id="fms-btn-variance-log">
						View Variance Log
					</button>
					<button class="btn btn-default fms-btn" id="fms-btn-manual-gl">
						Manual GL Entry
					</button>
				</div>

				<!-- Section C: Metrics -->
				<div class="fms-section fms-metrics-grid" id="fms-metrics-grid">
					<div class="fms-card" id="fms-card-revenue">
						<div class="fms-card-title">Today's Revenue</div>
						<div class="fms-card-value" id="fms-total-revenue">—</div>
						<div class="fms-card-sub" id="fms-revenue-breakdown"></div>
					</div>
					<div class="fms-card" id="fms-card-txn">
						<div class="fms-card-title">Transactions</div>
						<div class="fms-card-value" id="fms-txn-count">—</div>
						<div class="fms-card-sub" id="fms-avg-sale"></div>
					</div>
					<div class="fms-card" id="fms-card-inventory">
						<div class="fms-card-title">Fuel Inventory</div>
						<div class="fms-card-sub" id="fms-inventory-list"></div>
					</div>
				</div>

				<!-- Section D: Charts -->
				<div class="fms-section fms-charts-grid">
					<div class="fms-chart-card">
						<div class="fms-chart-title">Hourly Sales Trend</div>
						<div id="fms-chart-hourly" class="fms-chart-container"></div>
					</div>
					<div class="fms-chart-card">
						<div class="fms-chart-title">Sales by Fuel Type</div>
						<div id="fms-chart-fuel" class="fms-chart-container"></div>
					</div>
				</div>

				<!-- Leaderboard -->
				<div class="fms-section">
					<div class="fms-chart-title">Top Attendants Today</div>
					<table class="table fms-leaderboard" id="fms-leaderboard">
						<thead>
							<tr>
								<th>#</th>
								<th>Attendant</th>
								<th>Sales (KES)</th>
								<th>Transactions</th>
							</tr>
						</thead>
						<tbody id="fms-leaderboard-body"></tbody>
					</table>
				</div>

				<div class="fms-footer">
					Last refreshed: <span id="fms-refreshed-at">—</span>
					&nbsp;|&nbsp;
					<a href="#" id="fms-refresh-now">Refresh now</a>
				</div>
			</div>
		`);

		// Quick action handlers
		$("#fms-btn-close-shift").on("click", () => this._close_shift());
		$("#fms-btn-variance-log").on("click", () =>
			frappe.set_route("List", "Attendant Variance Log")
		);
		$("#fms-btn-manual-gl").on("click", () =>
			frappe.set_route("Form", "Journal Entry", "new-journal-entry-1")
		);
		$("#fms-refresh-now").on("click", (e) => {
			e.preventDefault();
			this.refresh(true);
		});
	}

	_add_company_selector() {
		this.page.add_field({
			fieldtype: "Link",
			fieldname: "company",
			options: "Company",
			label: "Company",
			change: () => {
				this.company = this.page.fields_dict.company.get_value();
				this.refresh(true);
			},
		});
	}

	refresh(invalidate = false) {
		const $dash = $(".fms-dashboard");
		$dash.addClass("fms-loading");

		const args = { company: this.company || "" };
		if (invalidate) {
			frappe.call({
				method: "fms.fms.api.dashboard.invalidate_dashboard_cache",
				args: { company: this.company || "" },
			});
		}

		frappe.call({
			method: "fms.fms.api.dashboard.get_dashboard_data",
			args,
			callback: (r) => {
				$dash.removeClass("fms-loading");
				if (r.message && !r.message.error) {
					this.company = r.message.company;
					this._render(r.message);
				} else {
					frappe.msgprint(r.message?.error || "Failed to load dashboard data");
				}
			},
			error: () => $dash.removeClass("fms-loading"),
		});
	}

	_render(data) {
		this._render_status(data.shift_status, data.attendant_status, data.gl_status);
		this._render_metrics(data.revenue, data.transactions);
		this._render_inventory(data.inventory);
		this._render_hourly_chart(data.hourly_trend);
		this._render_fuel_chart(data.fuel_type_breakdown);
		this._render_leaderboard(data.top_attendants);
		$("#fms-refreshed-at").text(data.refreshed_at);

		// Enable/disable close button
		const canClose =
			data.shift_status?.status === "Active" &&
			data.attendant_status?.total > 0 &&
			data.attendant_status?.reconciled === data.attendant_status?.total;
		$("#fms-btn-close-shift").prop("disabled", !canClose);
	}

	_render_status(shift, attendant, gl) {
		const color = shift?.color || "grey";
		const label = shift?.label
			? `${shift.label} · ${shift.status}`
			: shift?.label || "No active shift";

		$("#fms-shift-badge")
			.text(label)
			.attr("class", `fms-badge fms-badge-${color}`);

		const attTxt =
			attendant?.total > 0
				? `${attendant.reconciled}/${attendant.total} reconciled`
				: "No attendants";
		$("#fms-attendant-status").text(attTxt);

		const glTxt = gl?.last_posted
			? `GL: ${gl.last_posted} ✓`
			: "GL: Not posted";
		$("#fms-gl-status").text(glTxt);
	}

	_render_metrics(revenue, txn) {
		$("#fms-total-revenue").text(
			frappe.format(revenue?.total || 0, { fieldtype: "Currency" })
		);

		const breakdown = (revenue?.products || [])
			.map(
				(p) =>
					`<span class="fms-product-row">
						<b>${p.product}</b>: ${p.qty.toFixed(1)} L · ${frappe.format(p.amount, { fieldtype: "Currency" })}
					</span>`
			)
			.join("");
		$("#fms-revenue-breakdown").html(breakdown);

		$("#fms-txn-count").text(txn?.count || 0);
		$("#fms-avg-sale").text(
			`Avg: ${frappe.format(txn?.avg_sale || 0, { fieldtype: "Currency" })}`
		);
	}

	_render_inventory(inventory) {
		const html = (inventory || [])
			.map((i) => {
				const level = i.qty > 5000 ? "green" : i.qty > 1000 ? "yellow" : "red";
				return `<div class="fms-inv-row fms-inv-${level}">
					<b>${i.tank}</b>: ${i.qty.toFixed(0)} L
				</div>`;
			})
			.join("") || "<span class='text-muted'>No dip readings today</span>";
		$("#fms-inventory-list").html(html);
	}

	_render_hourly_chart(data) {
		const labels = (data || []).map((d) => `${d.hour}:00`);
		const values = (data || []).map((d) => d.amount);

		if (this.chart_hourly) {
			this.chart_hourly.update({ labels, datasets: [{ values }] });
		} else {
			this.chart_hourly = new frappe.Chart("#fms-chart-hourly", {
				type: "line",
				data: { labels, datasets: [{ name: "Revenue (KES)", values }] },
				colors: ["#2490EF"],
				height: 200,
				axisOptions: { xIsSeries: 1 },
				lineOptions: { hideDots: 0, heatline: 0 },
			});
		}
	}

	_render_fuel_chart(data) {
		const labels = (data || []).map((d) => d.label);
		const values = (data || []).map((d) => d.value);

		if (this.chart_fuel) {
			this.chart_fuel.update({ labels, datasets: [{ values }] });
		} else {
			this.chart_fuel = new frappe.Chart("#fms-chart-fuel", {
				type: "pie",
				data: { labels, datasets: [{ values }] },
				colors: ["#2490EF", "#5E64FF", "#743EE2"],
				height: 200,
			});
		}
	}

	_render_leaderboard(attendants) {
		const rows = (attendants || [])
			.map(
				(a, i) => `
				<tr>
					<td>${i + 1}</td>
					<td>${a.name}</td>
					<td>${frappe.format(a.sales, { fieldtype: "Currency" })}</td>
					<td>${a.transactions}</td>
				</tr>`
			)
			.join("");
		$("#fms-leaderboard-body").html(
			rows || '<tr><td colspan="4" class="text-muted text-center">No data yet</td></tr>'
		);
	}

	_close_shift() {
		const shift = $("#fms-shift-badge").data("shift-name");
		if (!shift) {
			frappe.msgprint("No active shift found");
			return;
		}
		frappe.confirm("Close current shift?", () => {
			frappe.set_route("Form", "Shift", shift);
		});
	}

	_start_auto_refresh() {
		this.refresh_interval = setInterval(() => this.refresh(), this.REFRESH_MS);
	}

	destroy() {
		if (this.refresh_interval) clearInterval(this.refresh_interval);
	}
}
