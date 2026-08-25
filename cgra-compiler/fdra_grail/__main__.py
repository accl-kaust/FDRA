"""Command-line fabric export and mapping-to-native lowering."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import Deployment, FDRADesign, FabricError


def _deployment(path):
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise FabricError(f"cannot read deployment {path}: {error}") from error
    if not isinstance(document, dict) or set(document) != {"schema", "buffers"}:
        raise FabricError("deployment keys must be exactly schema and buffers")
    if document["schema"] != "fdra-deployment/1" or not isinstance(document["buffers"], dict):
        raise FabricError("unsupported or malformed FDRA deployment")
    buffers = {}
    for key, value in document["buffers"].items():
        try:
            memory_id = int(key)
        except ValueError as error:
            raise FabricError(f"deployment memoryId {key!r} is not decimal") from error
        if str(memory_id) != key:
            raise FabricError(f"deployment memoryId {key!r} is not canonical decimal")
        buffers[memory_id] = value
    return Deployment(buffers)


def _write_json(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _parser():
    parser = argparse.ArgumentParser(prog="python3 -m fdra_grail")
    commands = parser.add_subparsers(dest="command", required=True)
    fabric = commands.add_parser("fabric", help="emit cgra-fabric/1")
    lower = commands.add_parser("lower", help="emit fdra-native-fields/1")
    program = commands.add_parser("program", help="emit packed fdra-native-program/1")
    for command in (fabric, lower, program):
        command.add_argument("--adg", required=True)
        command.add_argument("--operations", required=True)
        command.add_argument("--output", required=True)
    for command in (lower, program):
        command.add_argument("--mapping", required=True)
        command.add_argument("--deployment", required=True)
    program.add_argument("--packer", required=True)
    return parser


def main(argv=None):
    arguments = _parser().parse_args(argv)
    try:
        design = FDRADesign(arguments.adg, arguments.operations)
        if arguments.command == "fabric":
            design.write_fabric(arguments.output)
            return 0
        native = design.lower_mapping(
            arguments.mapping, deployment=_deployment(arguments.deployment),
        ).native_request()
        if arguments.command == "lower":
            _write_json(arguments.output, native)
            return 0
        output = Path(arguments.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".json", prefix="fdra-fields-",
            dir=str(output.parent), delete=False,
        ) as request:
            json.dump(native, request, indent=2, sort_keys=True)
            request.write("\n")
            request_path = Path(request.name)
        with tempfile.NamedTemporaryFile(
            suffix=".json", prefix="fdra-program-", dir=str(output.parent), delete=False,
        ) as packed:
            packed_path = Path(packed.name)
        try:
            try:
                result = subprocess.run(
                    [arguments.packer, arguments.adg, str(request_path), str(packed_path)],
                    check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
            except OSError as error:
                raise FabricError(f"cannot execute native packer: {error}") from error
            if result.returncode:
                message = result.stderr.strip() or result.stdout.strip() or "native packer failed"
                raise FabricError(message)
            packed_path.replace(output)
        finally:
            request_path.unlink(missing_ok=True)
            packed_path.unlink(missing_ok=True)
        return 0
    except FabricError as error:
        print(f"fdra-grail: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
