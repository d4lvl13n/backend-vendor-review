#!/usr/bin/env bash
# Apply the branded transactional-email templates to the live Saleor user_email plugin.
#
#   ./install.sh           # build dist/*.html and load them into the DB
#   ./install.sh --revert  # restore Saleor's stock default templates
#
# Templates live in the `plugins_emailtemplate` table (one row per event, linked
# to the user_email PluginConfiguration). Saleor reads them at send time, so no
# container restart is needed. Source of truth: build_email_templates.py.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
API="${SALEOR_API_CONTAINER:-saleor-api-1}"
PLUGIN="mirumee.notifications.user_email"

if [[ "${1:-}" == "--revert" ]]; then
  echo "Reverting to Saleor default templates..."
  docker exec -i "$API" bash -lc "cd /app && python manage.py shell" <<PY
from saleor.plugins.models import PluginConfiguration, EmailTemplate
pc = PluginConfiguration.objects.get(identifier="$PLUGIN")
n = EmailTemplate.objects.filter(plugin_configuration=pc).update(value="DEFAULT")
print("reset", n, "templates to DEFAULT")
PY
  echo "Done. Stock templates are live again."
  exit 0
fi

echo "Building templates..."
python3 "$HERE/build_email_templates.py"

echo "Copying into $API..."
docker cp "$HERE/dist" "$API:/tmp/email_dist"

echo "Installing into DB..."
docker exec -i "$API" bash -lc "cd /app && python manage.py shell" <<PY
import os, glob
from saleor.plugins.models import PluginConfiguration, EmailTemplate
pc = PluginConfiguration.objects.get(identifier="$PLUGIN")
for f in sorted(glob.glob("/tmp/email_dist/*.html")):
    name = os.path.basename(f)[:-5]
    EmailTemplate.objects.update_or_create(
        plugin_configuration=pc, name=name, defaults={"value": open(f).read()})
    print("installed", name)
PY
echo "Done. New templates are live (read from DB at send time)."
