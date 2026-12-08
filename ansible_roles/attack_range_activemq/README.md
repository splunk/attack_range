# attack_range_activemq

Installs [Apache ActiveMQ Classic](https://activemq.apache.org/components/classic/) on Windows Server as the `ActiveMQ` service, with an Eclipse Temurin 17 JDK.

The default version, 5.18.2, is affected by CVE-2023-46604, a remote code execution flaw in the OpenWire protocol on TCP 61616 that was fixed in 5.18.3. Use the role only in an isolated lab.

The role:

- installs Temurin 17 into `ar_activemq_java_home` and sets `JAVA_HOME` and `PATH`
- extracts ActiveMQ to `C:\apache-activemq-<version>` and installs it as an automatic service
- binds the web console (`http://<host>:8161/admin`, default login `admin` / `admin`) to all addresses
- opens the OpenWire, web console, AMQP, STOMP, and MQTT ports in the Windows firewall
- optionally forwards `data\activemq.log` and `data\audit.log` to Splunk. Run `attack_range_windows` first, because it installs the Universal Forwarder.

## Role Variables

| Variable | Default | Meaning |
|---|---|---|
| `ar_activemq_version` | `5.18.2` | ActiveMQ Classic release, downloaded from Maven Central |
| `ar_activemq_sha512` | Apache's SHA-512 for 5.18.2 | Checksum of the archive; set `""` to skip when changing the version |
| `ar_activemq_home` | `C:\apache-activemq-<version>` | Directory the archive extracts to |
| `ar_activemq_web_console_host` | `0.0.0.0` | Web console bind address |
| `ar_activemq_java_url` | Adoptium Temurin 17 JDK MSI | Java installer |
| `ar_activemq_java_home` | `C:\Program Files\Java\temurin17` | JDK install directory |
| `ar_activemq_splunk_monitor` | `true` | Forward ActiveMQ logs with the Universal Forwarder |
| `ar_activemq_splunk_index` | `win` | Splunk index for those logs |

## Example Playbook

```yaml
- hosts: activemq
  roles:
    - attack_range_activemq
```

## License
Apache License 2.0

## Author Information
This role was created by [P4T12ICK](https://github.com/P4T12ICK).
