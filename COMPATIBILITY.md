# Compatibility

## Supported releases

Fixes, including security fixes, are only released for the most recent version. A major version therefore reaches its end of life on the day the next major version is published, and within a major version only the latest minor release is maintained. There is no fixed release cadence: a new major version is published whenever breaking changes accumulate, in practice every few weeks to a few months.

Which Ansible role is proven to run on which OS?

| Role                                  | Deb 12 | Deb 13 | RHEL 8 | RHEL 9 | RHEL 10 | Ubu 22.04 | Ubu 24.04 | Ubu 26.04 | Other                                        |
|---------------------------------------|:------:|:------:|:------:|:------:|:-------:|:---------:|:---------:|:---------:|----------------------------------------------|
| acme_sh                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| aide                                  |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| alternatives                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| ansible_init                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35+                                   |
| apache_httpd                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | no OWASP CRS on Ubu 22.04, ModSecurity 2.9.5 |
| apache_solr                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| apache_tomcat                         |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| apps                                  |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| at                                    |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35                                    |
| audit                                 |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| bind                                  |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| bitwarden_server                      |   -    |   x    |   -    |   -    |    x    |     -     |     -     |     x     | systemd 256+                                 |
| blocky                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| bootloader                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 44                                    |
| borg_local                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| certmonger                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| chromium_headless                     |   x    |   x    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| chrony                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| clamav                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| cloud_init                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| cockpit                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35                                    |
| collabora                             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| collect_rpmnew_rpmsave                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 40                                    |
| core_dumps                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| coturn                                |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| cron_permissions                      |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| crypto_policy                         |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| curaline                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | x86_64 only                                  |
| dnf                                   |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| dnf_makecache                         |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| dnf_versionlock                       |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| docker                                |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| duplicati                             |   -    |   -    |   -    |   -    |    -    |     -     |     -     |     -     | Windows Server 2019, 2022, 2025              |
| duplicity                             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| elastic_agent                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| elastic_agent_fleet_server            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| elasticsearch                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| exoscale_vm                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35+                                   |
| fail2ban                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| fangfrisch                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| files                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| firewall                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| freeipa_client                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| freeipa_server                        |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| freeradius                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| github_project_createrepo             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| gitlab_ce                             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| glances                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| glpi_agent                            |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| grafana                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| grafana_grizzly                       |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| grav                                  |   x    |   x    |   x    |   x    |    x    |     -     |     x     |     x     |                                              |
| graylog_datanode                      |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| graylog_server                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| hapi_fhir                             |   -    |   x    |   x    |   x    |    x    |     -     |     x     |     x     |                                              |
| haveged                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| hetzner_vm                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35+                                   |
| hostname                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Windows                                      |
| icinga2_agent                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35                                    |
| icinga2_master                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icinga_kubernetes                     |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icinga_kubernetes_web                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingadb                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingadb_web                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_businessprocess     |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_company             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_cube                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_director            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_doc                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_fileshipper         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_generictts          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_grafana             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_incubator           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_jira                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_pdfexport           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_reporting           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_vspheredb           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_module_x509                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| icingaweb2_theme_linuxfabrik          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| influxdb                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| infomaniak_vm                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35+                                   |
| kdump                                 |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| keepalived                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| kernel_modules                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| kernel_settings                       |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| keycloak                              |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| kibana                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| kvm_host                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| kvm_vm                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| libmaxminddb                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| librenms                              |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| libreoffice                           |   x    |   x    |   x    |   x    |    -    |     x     |     x     |     x     |                                              |
| login                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35+                                   |
| logrotate                             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora                                       |
| logstash                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| lvm                                   |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| lynis                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| mailto_root                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| mailx                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora                                       |
| mariadb_server                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Galera on Debian is untested                 |
| mastodon                              |   -    |   x    |   -    |   x    |    x    |     -     |     x     |     x     | RHEL 8: rootless Podman needs cgroup v2      |
| matomo_import_logs                    |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| maxmind_geoip                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| mirror                                |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| mod_maxminddb                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| mongodb                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| monitoring_plugins                    |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Debian 9, Fedora, SLES 15, SLES 16, Windows  |
| monitoring_plugins_grafana_dashboards |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| moodle                                |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| motd                                  |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| mount                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| network                               |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| nextcloud                             |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| nextcloud_whiteboard_server           |   -    |   x    |   -    |   -    |    x    |     -     |     -     |     x     | systemd 256+                                 |
| nfs_client                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| nfs_server                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| nodejs                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| open_integration_engine               |   -    |   x    |   x    |   x    |    x    |     -     |     x     |     x     |                                              |
| open_vm_tools                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| opensearch                            |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | OpenSearch 2.x not on RHEL 10                |
| openvpn_server                        |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| php                                   |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| podman_containers                     |   -    |   x    |   x    |   x    |    x    |     -     |     x     |     x     | RHEL 8: rootful only (cgroup v1). Debian 12, Ubuntu 22.04: Podman older than 4.4, no Quadlets |
| policycoreutils                       |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     | Fedora 35                                    |
| postfix                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35                                    |
| postgresql_server                     |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| proxysql                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| pulp                                  |   -    |   -    |   -    |   -    |    x    |     -     |     -     |     -     |                                              |
| python                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Windows                                      |
| python_venv                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35                                    |
| qemu_guest_agent                      |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| r                                     |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| redis                                 |   x    |   x    |   x    |   x    |    -    |     x     |     x     |     x     | RHEL 10: no Redis, use the `valkey` role     |
| regula_document_reader                |   -    |   -    |   -    |   x    |    x    |     -     |     -     |     -     |                                              |
| regula_face                           |   -    |   -    |   -    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_baseos                           |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_collabora                        |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_collabora_code                   |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_debian_base                      |   x    |   x    |   -    |   -    |    -    |     x     |     x     |     x     |                                              |
| repo_docker                           |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_elasticsearch                    |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_epel                             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_gitlab_ce                        |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_gitlab_runner                    |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_grafana                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_graylog                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_icinga                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 43                                    |
| repo_influxdb                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_linuxfabrik                      |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 44, openSUSE Leap 15, SLES 15 and 16  |
| repo_mariadb                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_mongodb                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_monitoring_plugins               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | SLES 15, SLES 16                             |
| repo_mydumper                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_opensearch                       |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | OpenSearch 2.x not on Deb 13 and RHEL 10     |
| repo_openvpn                          |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_postgresql                       |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_proxysql                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| repo_redis                            |   x    |   x    |   -    |   -    |    -    |     x     |     x     |     x     |                                              |
| repo_regula                           |   -    |   -    |   -    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_remi                             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_rpmfusion                        |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| repo_sury                             |   x    |   x    |   -    |   -    |    -    |     x     |     x     |     x     |                                              |
| rocketchat                            |   -    |   x    |   x    |   x    |    x    |     -     |     x     |     x     | Fedora 35                                    |
| rpm                                   |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| rstudio_server                        |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     | x86_64 only, RHEL 10 uses the RHEL 9 build   |
| rsyslog                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| schedule_reboot                       |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| selinux                               |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| shared                                |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | controller-side helper, target OS irrelevant |
| shell                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| shiny_server                          |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     | x86_64 only, the vendor ships no other build |
| snmp                                  |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| squid                                 |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| sshd                                  |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora                                       |
| sudoers                               |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| system_update                         |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| systemd_journald                      |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| systemd_unit                          |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| telegraf                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| timezone                              |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora 35, Windows                           |
| tmux                                  |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     |                                              |
| tools                                 |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | Fedora                                       |
| trend_micro_v1es                      |        |        |   x    |   x    |    x    |           |     x     |           |                                              |
| unattended_upgrades                   |   x    |   x    |   -    |   -    |    -    |     x     |     x     |     x     |                                              |
| uptimerobot                           |   x    |   x    |   x    |   x    |    x    |     x     |     x     |     x     | controller-side, talks to UptimeRobot API    |
| valkey                                |   -    |   x    |   x    |   x    |    x    |     -     |     x     |     x     | no Valkey in Deb 12 / Ubu 22.04              |
| vsftpd                                |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| w32time                               |   -    |   -    |   -    |   -    |    -    |     -     |     -     |     -     | Windows Server 2019, 2022, 2025              |
| windows_settings                      |   -    |   -    |   -    |   -    |    -    |     -     |     -     |     -     | Windows Server 2019, 2022, 2025              |
| wordpress                             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     |                                              |
| yum_utils                             |   -    |   -    |   x    |   x    |    x    |     -     |     -     |     -     | Fedora 35                                    |

Legend:

* `Deb` = Debian, `Ubu` = Ubuntu.
* empty: unknown, untested or not implemented
* `x`: tested, works on this OS
* `(x)`: should work, but untested (inferred from role code)
* `-`: definitely does not work on this OS
