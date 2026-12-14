[Docs](README.md)

# Custom images

Some labs need machines that no marketplace offers, such as Cisco's FMCv and FTDv appliances. You can upload a virtual hard disk and turn it into an Azure managed image, then use that image in a `ServerBinding`.

## Upload

```bash
attack-range upload azure custom_images/azure/Cisco_Secure_FW_Mgmt_Center_Virtual_Azure-10.1.1-1.vhd.bz2 \
  --region westeurope
```

| Option | Default | Meaning |
|---|---|---|
| `--region` | (required) | Azure region of the image. Use the region you build in. |
| `--os-type` | `Linux` | `Linux` or `Windows` |
| `--generation` | `V1` | Hyper-V generation, `V1` or `V2` |

The command creates a resource group, a storage account, and a managed image, named like other Attack Range resources: `<resource>-<id>-<user name>`. It prints the image id, which you use as `azure.imageId`:

```yaml
azure:
  size: Standard_D16s_v5
  imageId: /subscriptions/<subscription>/resourceGroups/<group>/providers/Microsoft.Compute/images/<image>
```

Or pass it at build time, without editing the template:

```bash
attack-range build templates/azure/ar_azure_cisco_lab \
  --set 'fmc-azure.spec.azure.imageId=<image id>'
```

**File types**

- A **`.vhd`** is uploaded directly from your machine. Its size must be a multiple of 512 bytes.
- A **`.vhd.bz2`** is too big to extract locally in most cases. Attack Range creates a temporary Ubuntu VM with a 1 TB data disk, copies the archive there, extracts and uploads it from the VM, and deletes the VM.

With Docker, put the files into the repository's `custom_images/` folder and use the path inside the container, such as `/app/custom_images/azure/fmc.vhd.bz2`.

Uploads take a while. The command writes its log to `~/.attack_range/logs/images/`.

## In the web console

On the **Images** page, drop a `.vhd` or `.vhd.bz2` file and pick the region, OS, and generation. The browser sends the file to the API in parts. Keep the page open until the transfer finishes. If it is interrupted, choosing the same file again resumes it. The Azure upload then runs in the background, and its log appears under **Activity**.

## List and delete

```bash
attack-range upload list
attack-range upload delete <name or image id>
```

Uploaded images are recorded in `~/.attack_range/images.yaml`. `upload delete` deletes the resource group that the upload created, including the image, and removes the record. It asks for confirmation unless you pass `--yes`.

> [!NOTE]
> Only images uploaded from this machine, or from another machine that shares the home folder, are listed. The images stay in Azure until you delete them, even when no range uses them.
