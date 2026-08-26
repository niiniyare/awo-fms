frappe.listview_settings["Shift"] = {
	add_fields: ["shift_date", "shift_label", "company", "shift_status", "opened_at", "closed_at"],
	get_indicator(doc) {
		const map = {
			"Closed": "green",
			"Active": "blue",
			"Ready to Close": "yellow",
			"Dispute": "red",
			"Open": "grey",
		};
		return [__(doc.shift_status), map[doc.shift_status] || "grey", `shift_status,=,${doc.shift_status}`];
	},
	onload(listview) {
		listview.filter_area.add([
			["Shift", "shift_date", "=", frappe.datetime.get_today()],
		]);
	},
};
