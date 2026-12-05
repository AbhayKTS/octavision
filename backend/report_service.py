"""Evidence-based summaries from saved events and current zone configuration."""
import json
from collections import Counter
from roi_service import validate_geometry
from datetime import datetime, timedelta, timezone


def generate_report(db, period, site_id=None):
    if period not in ('daily', 'weekly', 'monthly'):
        raise ValueError('period must be daily, weekly or monthly')
    days = {'daily': 1, 'weekly': 7, 'monthly': 30}[period]
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days - 1)
    params = [start.isoformat(), end.isoformat()]
    condition = "date(v.occurred_at) BETWEEN ? AND ? AND v.source IN ('model','adapter')"
    if site_id is not None:
        if not db.execute('SELECT 1 FROM sites WHERE id=?', (site_id,)).fetchone():
            raise LookupError('Site not found.')
        condition += ' AND v.site_id=?'
        params.append(site_id)
    rows = db.execute(f'''SELECT v.id,v.status,v.ppe_type,v.source,v.occurred_at,v.site_id,v.camera_id,v.zone_id,v.snapshot_path,date(v.occurred_at) event_day,s.name site_name,
                          COALESCE(c.name, 'Unknown camera') camera_name,
                          COALESCE(z.name, 'Unassigned zone') zone_name
                          FROM violations v JOIN sites s ON s.id=v.site_id
                          LEFT JOIN cameras c ON c.id=v.camera_id LEFT JOIN zones z ON z.id=v.zone_id
                          WHERE {condition} ORDER BY v.occurred_at DESC''', params).fetchall()
    test_condition = "date(v.occurred_at) BETWEEN ? AND ? AND v.source IN ('simulated','api_test')"
    if site_id is not None:
        test_condition += ' AND v.site_id=?'
    tests = db.execute(f'SELECT COUNT(*) FROM violations v WHERE {test_condition}', params).fetchone()[0]
    counts = {}
    for row in rows:
        key = row['ppe_type']
        counts[key] = counts.get(key, 0) + 1
    breakdown = [{'equipment': k, 'count': v} for k, v in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]
    daily_counts = Counter(row['event_day'] for row in rows)
    daily_trend = [{'date': (start + timedelta(days=i)).isoformat(), 'count': daily_counts[(start + timedelta(days=i)).isoformat()]} for i in range(days)]
    locations = Counter((row['site_id'], row['camera_id'], row['zone_id'], row['site_name'], row['camera_name'], row['zone_name']) for row in rows)
    by_location = [{'site_id': key[0], 'camera_id': key[1], 'zone_id': key[2], 'site': key[3], 'camera': key[4], 'zone': key[5], 'count': count} for key, count in sorted(locations.items(), key=lambda item: (-item[1], item[0][3:]))]
    sites_types = Counter((row['site_id'], row['site_name'], row['ppe_type']) for row in rows)
    by_site_equipment = [{'site_id': key[0], 'site': key[1], 'equipment': key[2], 'count': count} for key, count in sorted(sites_types.items(), key=lambda item: (item[0][1].lower(), -item[1], item[0][2]))]
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=days-1)
    previous_params = [previous_start.isoformat(), previous_end.isoformat()] + ([site_id] if site_id is not None else [])
    previous_total = db.execute(f'SELECT COUNT(*) FROM violations v WHERE {condition}', previous_params).fetchone()[0]
    evidence_linked = sum(bool((row['snapshot_path'] or '').strip()) for row in rows)
    site_clause = ' WHERE s.id=? AND z.archived_at IS NULL AND s.archived_at IS NULL AND (z.camera_id IS NULL OR c.archived_at IS NULL)' if site_id is not None else ' WHERE z.archived_at IS NULL AND s.archived_at IS NULL AND (z.camera_id IS NULL OR c.archived_at IS NULL)'
    zone_rows = db.execute('''SELECT z.id,z.name,z.enabled,z.geometry,z.camera_id,s.name site_name,
                            (SELECT COUNT(*) FROM cameras cams WHERE cams.site_id=s.id AND cams.archived_at IS NULL) camera_count
                            FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id''' + site_clause + ' ORDER BY s.name,z.name', ([site_id] if site_id is not None else [])).fetchall()
    checks = []
    for z in zone_rows:
        issues = []
        if not z['camera_count']: issues.append('No camera registered for this site.')
        if z['camera_id'] is None: issues.append('No specific camera assigned; verify intended camera coverage.')
        if not z['geometry']:
            issues.append('Boundary is not configured.')
        else:
            try:
                validate_geometry(json.loads(z['geometry']))
            except (ValueError, TypeError):
                issues.append('Boundary geometry is invalid.')
        if not z['enabled']: issues.append('Zone is disabled.')
        checks.append({'zone_id': z['id'], 'zone': z['name'], 'site': z['site_name'], 'issues': issues})
    recommendations = []
    if breakdown:
        recommendations.append(f"Review the {breakdown[0]['count']} recorded {breakdown[0]['equipment'].replace('_', ' ')} event(s), including evidence and camera conditions.")
    else:
        recommendations.append('No model or adapter violations were recorded in this period; this alone does not establish compliance or camera coverage.')
    if any(c['issues'] for c in checks): recommendations.append('Review the zone configuration issues listed below before relying on monitoring.')
    if not checks: recommendations.append('No zones are configured in this scope; review site and camera setup.')
    recommendations.append('Verify model coverage and validate detections against site footage; missing records do not prove PPE compliance.')
    return {'period': period, 'start_date': start.isoformat(), 'end_date': end.isoformat(), 'timezone': 'UTC',
            'generated_at': datetime.now(timezone.utc).isoformat(), 'method': 'rule_based',
            'total_events': len(rows), 'open_events': sum(row['status'] == 'Open' for row in rows),
            'resolved_events': sum(row['status'] == 'Resolved' for row in rows), 'excluded_test_events': tests,
            'by_equipment': breakdown, 'by_location': by_location, 'by_site_equipment': by_site_equipment, 'daily_trend': daily_trend,
            'previous_period': {'start_date': previous_start.isoformat(), 'end_date': previous_end.isoformat(), 'total_events': previous_total},
            'evidence_references': {'linked': evidence_linked, 'missing': len(rows)-evidence_linked},
            'recent_events': [dict(row) for row in rows[:10]],
            'zone_checks': checks, 'recommendations': recommendations,
            'limitations': ['Zone checks describe current configuration, not historical monitoring uptime.', 'Counts include model and adapter events only; simulated and API test events are excluded.', 'Compliance percentage and model accuracy cannot be determined from violation records alone.', 'Camera connectivity and model class compatibility were not checked.', 'Evidence counts reflect stored references, not verification that image files exist.', 'Events are not unique workers; duplicates and detection gaps can affect counts.', 'Previous-period counts are not adjusted for monitoring time.']}


def generate_site_trends(db, period, site_id=None):
    """Daily UTC site event counts, including explicitly labelled test events."""
    if period not in ('daily', 'weekly', 'monthly'):
        raise ValueError('period must be daily, weekly or monthly')
    days = {'daily': 1, 'weekly': 7, 'monthly': 30}[period]
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days - 1)
    if site_id is not None and not db.execute('SELECT 1 FROM sites WHERE id=?', (site_id,)).fetchone():
        raise LookupError('Site not found.')
    params = [start.isoformat(), end.isoformat()]
    site_filter = ''
    if site_id is not None:
        site_filter = ' AND v.site_id=?'
        params.append(site_id)
    records = db.execute('''SELECT v.site_id, date(v.occurred_at) day, COUNT(*) count,
                            SUM(CASE WHEN v.source IN ('simulated','api_test') THEN 1 ELSE 0 END) test_count
                            FROM violations v WHERE date(v.occurred_at) BETWEEN ? AND ?''' + site_filter +
                         ' GROUP BY v.site_id, date(v.occurred_at)', params).fetchall()
    counts = {(row['site_id'], row['day']): (row['count'], row['test_count']) for row in records}
    hourly = {}
    if period == 'daily':
        hour_rows = db.execute('''SELECT v.site_id, strftime('%H', v.occurred_at) hour, COUNT(*) count,
                                  SUM(CASE WHEN v.source IN ('simulated','api_test') THEN 1 ELSE 0 END) test_count
                                  FROM violations v WHERE date(v.occurred_at) BETWEEN ? AND ?''' + site_filter +
                               " GROUP BY v.site_id, strftime('%H', v.occurred_at)", params).fetchall()
        hourly = {(row['site_id'], row['hour']): (row['count'], row['test_count']) for row in hour_rows}
    relevant = {row['site_id'] for row in records}
    if site_id is None:
        sites = db.execute('SELECT id,name,archived_at FROM sites ORDER BY name COLLATE NOCASE,id').fetchall()
        sites = [s for s in sites if s['archived_at'] is None or s['id'] in relevant]
    else:
        sites = db.execute('SELECT id,name,archived_at FROM sites WHERE id=?', (site_id,)).fetchall()
    series = []
    for site in sites:
        points = []
        for i in range(24 if period == 'daily' else days):
            day = (start + timedelta(days=0 if period == 'daily' else i)).isoformat()
            count, test_count = hourly.get((site['id'], f'{i:02d}'), (0, 0)) if period == 'daily' else counts.get((site['id'], day), (0, 0))
            if period == 'daily': day += f'T{i:02d}:00:00Z'
            points.append({'date':day, 'count':count, 'test_count':test_count})
        series.append({'site_id':site['id'], 'site_name':site['name'], 'archived':bool(site['archived_at']),
                       'total_events':sum(p['count'] for p in points),
                       'test_events':sum(p['test_count'] for p in points), 'days':points})
    return {'period':period, 'granularity':'hour' if period == 'daily' else 'day', 'timezone':'UTC', 'start_date':start.isoformat(), 'end_date':end.isoformat(), 'sites':series}
