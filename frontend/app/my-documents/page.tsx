"use client";
import CustomTable, { HeadCell } from "@/components/CustomTable";
import useAuth from "@/hooks/useAuth";
import WithSidebar from "@/layouts/WithSidebar";
import { TableCell } from "@mui/material";
import axios from "axios";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { FaFileCirclePlus, FaSpinner } from "react-icons/fa6";
import { toast } from "react-toastify";
import Swal from "sweetalert2";

type Document = {
  id: string;
  title: string;
  created_at: string;
};

const headCells: readonly HeadCell[] = [
  { id: "title", numeric: false, label: "Title" },
  { id: "created_at", numeric: true, label: "Created At" },
  { id: "actions", numeric: true, label: "Actions" },
];

export default function MyDocuments() {
  const router = useRouter();
  const [records, setRecords] = useState<Document[]>([]);
  const [token, session] = useAuth();
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    if (!session) return;
    if (session.role === "admin") {
      router.push("/documents");
      return;
    }

    fetchMyDocuments();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, token]);

  const fetchMyDocuments = async () => {
    try {
      const response = await axios.get(
        process.env.NEXT_PUBLIC_API_URL + "/documents/my-documents",
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );
      const documents = response.data.data;
      setRecords(documents);
    } catch (error: any) {
      console.error(error);
      toast.error(error.response?.data?.message || "Failed to fetch documents");
    }
  };

  const handleCreateDocument = async () => {
    const { value: formValues } = await Swal.fire({
      title: "Upload Document",
      html:
        '<input id="swal-input1" class="swal2-input w-full max-w-xs px-4 py-2 border rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500" placeholder="Enter document title">' +
        '<input id="swal-input2" type="file" class="swal2-file mt-4 w-full max-w-xs px-4 py-2 border rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500" accept="application/pdf">',
      focusConfirm: false,
      showCancelButton: true,
      preConfirm: () => {
        const title = (document.getElementById("swal-input1") as HTMLInputElement).value;
        const file = (document.getElementById("swal-input2") as HTMLInputElement).files?.[0];
        if (!title || !file) {
          Swal.showValidationMessage("Please enter a title and select a file");
          return false;
        }
        return { title, file };
      },
    });

    if (!formValues) return;

    const { title, file } = formValues;

    if (file.type !== "application/pdf") {
      toast.error("Please select a PDF file");
      return;
    }

    const formData = new FormData();
    formData.append("title", title);
    formData.append("file", file);

    setUploading(true);
    try {
      await axios.post(
        `${process.env.NEXT_PUBLIC_API_URL}/documents/user-upload`,
        formData,
        {
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "multipart/form-data",
          },
        }
      );

      toast.success("Document uploaded successfully");
      fetchMyDocuments();
    } catch (error: any) {
      console.error(error);
      toast.error(error.response?.data?.detail || "Failed to upload document");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (id: string) => {
    const result = await Swal.fire({
      title: "Are you sure?",
      text: "You won't be able to revert this!",
      icon: "warning",
      showCancelButton: true,
      confirmButtonText: "Yes, delete it!",
      cancelButtonText: "No, cancel!",
    });

    if (!result.isConfirmed) return;

    try {
      await axios.delete(
        process.env.NEXT_PUBLIC_API_URL + `/documents/my-documents/${id}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      toast.success("Document deleted successfully");
      fetchMyDocuments();
    } catch (error: any) {
      console.error(error);
      toast.error(error.response?.data?.detail || "Failed to delete document");
    }
  };

  if (!session) return null;

  return (
    <WithSidebar>
      <div className="container mx-auto p-4 h-full overflow-auto scrollbar">
        <div className="flex items-center justify-between">
          <h1 className="text-slate-900 text-center mt-6 mb-8 font-bold text-3xl md:text-left">
            My Documents
          </h1>

          <button
            className="flex items-center justify-between gap-2 p-2 px-4 rounded text-white bg-blue-500 hover:bg-blue-600 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            onClick={handleCreateDocument}
            disabled={uploading}
          >
            {uploading ? (
              <>
                <FaSpinner className="animate-spin" /> Uploading
              </>
            ) : (
              <>
                <FaFileCirclePlus /> Upload Document
              </>
            )}
          </button>
        </div>

        <div className="bg-white rounded-lg shadow p-4">
          {records.length === 0 ? (
            <p className="text-gray-500 text-center py-8">
              You haven&apos;t uploaded any documents yet. Click &quot;Upload Document&quot; to get started!
            </p>
          ) : (
            <CustomTable
              data={records}
              headCells={headCells}
              tableRow={(row: Document) => (
                <>
                  <TableCell>{row.title}</TableCell>
                  <TableCell align="right">
                    {new Date(row.created_at).toLocaleString()}
                  </TableCell>
                  <TableCell align="right">
                    <button
                      className="text-red-500 hover:underline border-none bg-transparent"
                      onClick={() => handleDelete(row.id)}
                    >
                      Delete
                    </button>
                  </TableCell>
                </>
              )}
              totalRecords={records.length}
              handleChangePage={() => {}}
              handleChangeRowsPerPage={() => {}}
              page={0}
              rowsPerPage={records.length}
            />
          )}
        </div>
      </div>
    </WithSidebar>
  );
}

